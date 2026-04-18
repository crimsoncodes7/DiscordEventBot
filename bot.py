"""Discord Event Bot — modular game host.

Run with ``python bot.py`` after copying ``.env.example`` to ``.env`` and
filling in ``DISCORD_TOKEN``.
"""
from __future__ import annotations

import logging
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

from core.loader import load_games
from core.session_manager import SessionManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("eventbot")


def build_bot() -> commands.Bot:
    intents = discord.Intents.default()
    intents.message_content = True
    intents.members = True

    bot = commands.Bot(command_prefix="!", intents=intents)
    bot.sessions = SessionManager()  # type: ignore[attr-defined]

    @bot.event
    async def on_ready() -> None:
        guild_id = os.getenv("DISCORD_GUILD_ID")
        if guild_id:
            guild = discord.Object(id=int(guild_id))
            bot.tree.copy_global_to(guild=guild)
            synced = await bot.tree.sync(guild=guild)
        else:
            synced = await bot.tree.sync()
        log.info("Logged in as %s — synced %d commands", bot.user, len(synced))

    @bot.tree.command(name="games", description="List all available games.")
    async def games_cmd(interaction: discord.Interaction) -> None:
        lines = [f"**/{g.slash_command}** — {g.description}" for g in bot.games]  # type: ignore[attr-defined]
        await interaction.response.send_message(
            "\n".join(lines) or "No games loaded.", ephemeral=True
        )

    bot.games = load_games(bot)  # type: ignore[attr-defined]
    log.info("Loaded games: %s", [g.name for g in bot.games])  # type: ignore[attr-defined]
    return bot


def main() -> None:
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise SystemExit("DISCORD_TOKEN is not set. Copy .env.example to .env and fill it in.")
    build_bot().run(token)


if __name__ == "__main__":
    main()
