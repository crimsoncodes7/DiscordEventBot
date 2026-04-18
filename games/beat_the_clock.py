"""Beat the Clock — chess-clock-style trivia PvP.

Each player has a 30-second total clock. On your turn the clock ticks down
while you answer trivia; a correct answer passes the clock to the next
player. Run out of time and you're eliminated. Last player standing wins.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from pathlib import Path
from typing import Optional

import discord
from discord import app_commands

from core.game_base import GameModule, GameSession

GAME_NAME = "beat_the_clock"
STARTING_CLOCK_SECONDS = 30.0
JOIN_WINDOW_SECONDS = 30
TICK_SECONDS = 1.0

_QUESTIONS_PATH = Path(__file__).resolve().parent.parent / "data" / "trivia_questions.json"


def _load_questions() -> list[dict]:
    return json.loads(_QUESTIONS_PATH.read_text())


def _normalize(text: str) -> str:
    return "".join(ch.lower() for ch in text.strip() if ch.isalnum() or ch.isspace()).strip()


class JoinView(discord.ui.View):
    def __init__(self, session: GameSession, timeout: float) -> None:
        super().__init__(timeout=timeout)
        self.session = session
        self.start_event = asyncio.Event()

    @discord.ui.button(label="Join", style=discord.ButtonStyle.primary)
    async def join(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if self.session.add_player(interaction.user.id):
            await interaction.response.send_message(
                f"{interaction.user.mention} joined!", ephemeral=False
            )
        else:
            await interaction.response.send_message("You're already in.", ephemeral=True)

    @discord.ui.button(label="Start now", style=discord.ButtonStyle.success)
    async def start_now(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if interaction.user.id != self.session.host_id:
            await interaction.response.send_message("Only the host can start.", ephemeral=True)
            return
        if len(self.session.players) < 2:
            await interaction.response.send_message("Need at least 2 players.", ephemeral=True)
            return
        await interaction.response.send_message("Starting!", ephemeral=True)
        self.start_event.set()
        self.stop()


class BeatTheClock(GameModule):
    name = GAME_NAME
    description = "Chess-clock trivia PvP — 30s total clock per player."
    slash_command = "beat_the_clock"
    min_players = 2
    max_players = 8

    async def start(self, interaction: discord.Interaction) -> None:
        bot = self.bot
        channel = interaction.channel
        if channel is None:
            await interaction.response.send_message("Run this in a text channel.", ephemeral=True)
            return

        sessions = bot.sessions  # type: ignore[attr-defined]
        if sessions.active(channel.id):
            await interaction.response.send_message(
                "A game is already running in this channel.", ephemeral=True
            )
            return

        session = GameSession(channel_id=channel.id, host_id=interaction.user.id)
        session.add_player(interaction.user.id)
        sessions.start(channel.id, self.name, session)

        view = JoinView(session, timeout=JOIN_WINDOW_SECONDS)
        await interaction.response.send_message(
            f"**Beat the Clock** — lobby open for {JOIN_WINDOW_SECONDS}s. "
            f"Host: {interaction.user.mention}. Each player gets a "
            f"{int(STARTING_CLOCK_SECONDS)}s chess-clock. Click **Join**.",
            view=view,
        )

        try:
            await asyncio.wait_for(view.start_event.wait(), timeout=JOIN_WINDOW_SECONDS)
        except asyncio.TimeoutError:
            pass
        view.stop()

        if len(session.players) < self.min_players:
            await channel.send("Not enough players joined. Cancelling.")
            sessions.end(channel.id)
            return

        try:
            await self._run_match(channel, session)
        finally:
            sessions.end(channel.id)

    async def _run_match(self, channel: discord.abc.Messageable, session: GameSession) -> None:
        questions = _load_questions()
        random.shuffle(questions)
        q_iter = iter(questions)

        clocks: dict[int, float] = {pid: STARTING_CLOCK_SECONDS for pid in session.players}
        alive: list[int] = list(session.players)
        turn_idx = 0

        mentions = ", ".join(f"<@{pid}>" for pid in alive)
        await channel.send(f"Players: {mentions}\nGet ready… first up in 3 seconds.")
        await asyncio.sleep(3)

        while len(alive) > 1:
            current = alive[turn_idx % len(alive)]
            try:
                question = next(q_iter)
            except StopIteration:
                random.shuffle(questions)
                q_iter = iter(questions)
                question = next(q_iter)

            remaining = clocks[current]
            prompt = await channel.send(
                f"<@{current}> — **{remaining:.1f}s** on your clock.\n"
                f"❓ {question['q']}"
            )

            accepted = {_normalize(a) for a in question["a"]}
            won_turn, time_used = await self._await_answer(
                channel, current, remaining, accepted
            )
            clocks[current] = max(0.0, remaining - time_used)

            if won_turn:
                await channel.send(
                    f"✅ Correct! <@{current}> now has **{clocks[current]:.1f}s** left."
                )
                turn_idx += 1
            else:
                await channel.send(
                    f"⏰ Time! <@{current}> is out. Answer was: "
                    f"`{question['a'][0]}`."
                )
                alive.remove(current)
                # don't increment turn_idx — next player is now at this index

        winner = alive[0]
        await channel.send(f"🏆 **<@{winner}> wins Beat the Clock!**")

    async def _await_answer(
        self,
        channel: discord.abc.Messageable,
        user_id: int,
        clock_remaining: float,
        accepted: set[str],
    ) -> tuple[bool, float]:
        """Return (correct_before_timeout, seconds_elapsed)."""
        bot = self.bot
        loop = asyncio.get_running_loop()
        start = loop.time()
        deadline = start + clock_remaining

        def check(msg: discord.Message) -> bool:
            return (
                msg.channel.id == channel.id
                and msg.author.id == user_id
                and _normalize(msg.content) in accepted
            )

        try:
            timeout = max(0.0, deadline - loop.time())
            await bot.wait_for("message", timeout=timeout, check=check)
            return True, loop.time() - start
        except asyncio.TimeoutError:
            return False, clock_remaining
