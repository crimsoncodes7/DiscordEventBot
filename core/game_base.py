"""Base classes every game module plugs into.

Drop a new file into ``games/`` that subclasses :class:`GameModule` and sets
``name``/``description``/``slash_command``. The loader will wire it up as a
slash command automatically — no edits to the bot core required.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ClassVar

import discord

if TYPE_CHECKING:
    from discord import app_commands
    from discord.ext import commands


@dataclass
class GameSession:
    """Per-channel state shared by every game."""

    channel_id: int
    host_id: int
    players: list[int] = field(default_factory=list)
    data: dict = field(default_factory=dict)

    def add_player(self, user_id: int) -> bool:
        if user_id in self.players:
            return False
        self.players.append(user_id)
        return True


class GameModule(abc.ABC):
    """Abstract base for a game. One instance per bot, shared across guilds."""

    name: ClassVar[str] = ""
    description: ClassVar[str] = ""
    slash_command: ClassVar[str] = ""
    min_players: ClassVar[int] = 1
    max_players: ClassVar[int] = 32

    def __init__(self, bot: "commands.Bot") -> None:
        self.bot = bot

    @abc.abstractmethod
    async def start(self, interaction: discord.Interaction) -> None:
        """Entry point invoked when a user runs the game's slash command."""

    def register(self, tree: "app_commands.CommandTree") -> None:
        """Register this game's slash command. Override for extra options."""
        from discord import app_commands

        @app_commands.command(name=self.slash_command, description=self.description)
        async def _cmd(interaction: discord.Interaction) -> None:
            await self.start(interaction)

        tree.add_command(_cmd)
