"""Reverse Categories — 2-team bluffing/listing game.

Each team nominates a player per round. A category is revealed. Team A bids
a number N ("our player can name N in 30s"). Team B either raises (higher N)
or calls BS. When BS is called, the challenged team's nominated player has
30 seconds to list their bid number of items. Meet the bid, their team
scores; fall short, the other team scores.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
from pathlib import Path
from typing import Optional

import discord

from core.game_base import GameModule, GameSession

GAME_NAME = "reverse_categories"
JOIN_WINDOW_SECONDS = 45
LISTING_SECONDS = 30
DEFAULT_ROUNDS = 5

_CATEGORIES_PATH = Path(__file__).resolve().parent.parent / "data" / "categories.json"

_SPLIT_RE = re.compile(r"[\n,;]+")


def _load_categories() -> list[str]:
    return json.loads(_CATEGORIES_PATH.read_text())


def _count_unique_answers(text: str) -> int:
    parts = [p.strip().lower() for p in _SPLIT_RE.split(text) if p.strip()]
    return len(set(parts))


class TeamLobbyView(discord.ui.View):
    def __init__(self, session: GameSession, timeout: float) -> None:
        super().__init__(timeout=timeout)
        self.session = session
        self.start_event = asyncio.Event()
        session.data.setdefault("team_a", [])
        session.data.setdefault("team_b", [])

    def _remove_from_teams(self, user_id: int) -> None:
        for team in ("team_a", "team_b"):
            if user_id in self.session.data[team]:
                self.session.data[team].remove(user_id)

    @discord.ui.button(label="Join Team A", style=discord.ButtonStyle.primary)
    async def join_a(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self._remove_from_teams(interaction.user.id)
        self.session.data["team_a"].append(interaction.user.id)
        await interaction.response.send_message(
            f"{interaction.user.mention} joined **Team A**.", ephemeral=False
        )

    @discord.ui.button(label="Join Team B", style=discord.ButtonStyle.danger)
    async def join_b(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self._remove_from_teams(interaction.user.id)
        self.session.data["team_b"].append(interaction.user.id)
        await interaction.response.send_message(
            f"{interaction.user.mention} joined **Team B**.", ephemeral=False
        )

    @discord.ui.button(label="Start", style=discord.ButtonStyle.success)
    async def start_now(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if interaction.user.id != self.session.host_id:
            await interaction.response.send_message("Only the host can start.", ephemeral=True)
            return
        if not self.session.data["team_a"] or not self.session.data["team_b"]:
            await interaction.response.send_message(
                "Both teams need at least 1 player.", ephemeral=True
            )
            return
        await interaction.response.send_message("Starting!", ephemeral=True)
        self.start_event.set()
        self.stop()


class BidModal(discord.ui.Modal, title="Place your bid"):
    number = discord.ui.TextInput(
        label="How many can your player name?",
        placeholder="e.g. 7",
        required=True,
        max_length=3,
    )

    def __init__(self, minimum: int) -> None:
        super().__init__()
        self.minimum = minimum
        self.value: Optional[int] = None

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            n = int(str(self.number.value).strip())
        except ValueError:
            await interaction.response.send_message("Not a number.", ephemeral=True)
            return
        if n < self.minimum:
            await interaction.response.send_message(
                f"Must be at least {self.minimum}.", ephemeral=True
            )
            return
        self.value = n
        await interaction.response.send_message(f"Bid locked: **{n}**.", ephemeral=True)


class BidView(discord.ui.View):
    def __init__(
        self,
        acting_team_players: list[int],
        minimum: int,
        allow_bs: bool,
    ) -> None:
        super().__init__(timeout=60)
        self.acting_team = set(acting_team_players)
        self.minimum = minimum
        self.result: Optional[tuple[str, Optional[int]]] = None  # ("raise", n) | ("bs", None)
        self.done = asyncio.Event()
        if not allow_bs:
            # first bid of a round: no BS option
            self.remove_item(self.call_bs)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in self.acting_team:
            await interaction.response.send_message(
                "It's not your team's turn to act.", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Raise bid", style=discord.ButtonStyle.primary)
    async def raise_bid(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        modal = BidModal(minimum=self.minimum)
        await interaction.response.send_modal(modal)
        await modal.wait()
        if modal.value is None:
            return
        self.result = ("raise", modal.value)
        self.done.set()
        self.stop()

    @discord.ui.button(label="Call BS", style=discord.ButtonStyle.danger)
    async def call_bs(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.send_message("🚨 **BS called!**")
        self.result = ("bs", None)
        self.done.set()
        self.stop()


class ReverseCategories(GameModule):
    name = GAME_NAME
    description = "2-team bidding & listing game across shared categories."
    slash_command = "reverse_categories"
    min_players = 2
    max_players = 16

    async def start(self, interaction: discord.Interaction) -> None:
        channel = interaction.channel
        if channel is None:
            await interaction.response.send_message("Run this in a text channel.", ephemeral=True)
            return

        sessions = self.bot.sessions  # type: ignore[attr-defined]
        if sessions.active(channel.id):
            await interaction.response.send_message(
                "A game is already running in this channel.", ephemeral=True
            )
            return

        session = GameSession(channel_id=channel.id, host_id=interaction.user.id)
        sessions.start(channel.id, self.name, session)

        view = TeamLobbyView(session, timeout=JOIN_WINDOW_SECONDS)
        await interaction.response.send_message(
            f"**Reverse Categories** — lobby open for {JOIN_WINDOW_SECONDS}s.\n"
            f"Host: {interaction.user.mention}. Pick a team!",
            view=view,
        )

        try:
            await asyncio.wait_for(view.start_event.wait(), timeout=JOIN_WINDOW_SECONDS)
        except asyncio.TimeoutError:
            pass
        view.stop()

        team_a = session.data["team_a"]
        team_b = session.data["team_b"]
        if not team_a or not team_b:
            await channel.send("Both teams need at least one player. Cancelling.")
            sessions.end(channel.id)
            return

        try:
            await self._run_match(channel, session)
        finally:
            sessions.end(channel.id)

    async def _run_match(
        self, channel: discord.abc.Messageable, session: GameSession
    ) -> None:
        team_a: list[int] = session.data["team_a"]
        team_b: list[int] = session.data["team_b"]
        scores = {"A": 0, "B": 0}
        nominee_idx = {"A": 0, "B": 0}
        categories = _load_categories()
        random.shuffle(categories)

        rounds = min(DEFAULT_ROUNDS, len(categories))
        await channel.send(
            f"Team A: {', '.join(f'<@{p}>' for p in team_a)}\n"
            f"Team B: {', '.join(f'<@{p}>' for p in team_b)}\n"
            f"Best of **{rounds}** rounds. Starting in 3…"
        )
        await asyncio.sleep(3)

        for round_num in range(1, rounds + 1):
            category = categories[round_num - 1]
            nominee_a = team_a[nominee_idx["A"] % len(team_a)]
            nominee_b = team_b[nominee_idx["B"] % len(team_b)]
            nominee_idx["A"] += 1
            nominee_idx["B"] += 1

            starting_team = "A" if round_num % 2 == 1 else "B"
            await channel.send(
                f"━━━━━━━━━━━━━━━━━━\n"
                f"**Round {round_num}/{rounds}** — category: **{category}**\n"
                f"Team A nominee: <@{nominee_a}>   |   Team B nominee: <@{nominee_b}>\n"
                f"Team **{starting_team}** opens the bidding."
            )

            winning_bidder_team, final_bid = await self._run_bidding(
                channel, team_a, team_b, starting_team
            )
            if final_bid is None:
                await channel.send("No bid placed — round skipped.")
                continue

            nominee = nominee_a if winning_bidder_team == "A" else nominee_b
            await channel.send(
                f"<@{nominee}> — list **{final_bid}** items from *{category}* in "
                f"{LISTING_SECONDS}s. Separate with commas or newlines. Go!"
            )

            count = await self._collect_listing(channel, nominee, LISTING_SECONDS)
            if count >= final_bid:
                scores[winning_bidder_team] += 1
                await channel.send(
                    f"✅ <@{nominee}> listed **{count}** — Team "
                    f"**{winning_bidder_team}** scores!"
                )
            else:
                other = "B" if winning_bidder_team == "A" else "A"
                scores[other] += 1
                await channel.send(
                    f"❌ <@{nominee}> listed only **{count}** of {final_bid}. "
                    f"Team **{other}** scores!"
                )
            await channel.send(f"Score — A: {scores['A']} | B: {scores['B']}")

        if scores["A"] == scores["B"]:
            await channel.send(f"🤝 Tie game! A: {scores['A']} | B: {scores['B']}")
        else:
            winner = "A" if scores["A"] > scores["B"] else "B"
            await channel.send(
                f"🏆 **Team {winner} wins!** Final — A: {scores['A']} | B: {scores['B']}"
            )

    async def _run_bidding(
        self,
        channel: discord.abc.Messageable,
        team_a: list[int],
        team_b: list[int],
        starting_team: str,
    ) -> tuple[str, Optional[int]]:
        """Returns (team_that_owns_final_bid, final_bid) — 'BS' transfers ownership."""
        current_team = starting_team
        current_bid: Optional[int] = None
        owner_team = starting_team

        while True:
            acting_players = team_a if current_team == "A" else team_b
            is_first = current_bid is None
            view = BidView(
                acting_team_players=acting_players,
                minimum=(current_bid + 1) if current_bid is not None else 1,
                allow_bs=not is_first,
            )
            prompt_text = (
                f"Team **{current_team}** — place opening bid."
                if is_first
                else f"Team **{current_team}** — raise above **{current_bid}** or call BS."
            )
            msg = await channel.send(prompt_text, view=view)

            try:
                await asyncio.wait_for(view.done.wait(), timeout=60)
            except asyncio.TimeoutError:
                await msg.edit(content=prompt_text + " *(timed out)*", view=None)
                if current_bid is None:
                    return owner_team, None
                # timeout after an opening bid = implicit BS
                return owner_team, current_bid

            await msg.edit(view=None)
            action, value = view.result  # type: ignore[misc]
            if action == "raise":
                current_bid = value
                owner_team = current_team
                await channel.send(f"Team **{current_team}** bids **{value}**.")
                current_team = "B" if current_team == "A" else "A"
            else:  # bs
                return owner_team, current_bid

    async def _collect_listing(
        self,
        channel: discord.abc.Messageable,
        user_id: int,
        seconds: int,
    ) -> int:
        """Count unique comma/newline-separated answers from user in window."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        collected: list[str] = []

        def check(msg: discord.Message) -> bool:
            return msg.channel.id == channel.id and msg.author.id == user_id

        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            try:
                msg = await self.bot.wait_for("message", timeout=remaining, check=check)
            except asyncio.TimeoutError:
                break
            collected.append(msg.content)

        return _count_unique_answers("\n".join(collected))
