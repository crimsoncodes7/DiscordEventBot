"""Discovers and registers every ``GameModule`` subclass under ``games/``."""
from __future__ import annotations

import importlib
import inspect
import pkgutil
from typing import TYPE_CHECKING

from .game_base import GameModule

if TYPE_CHECKING:
    from discord.ext import commands


def load_games(bot: "commands.Bot") -> list[GameModule]:
    import games as games_pkg

    loaded: list[GameModule] = []
    for mod_info in pkgutil.iter_modules(games_pkg.__path__):
        module = importlib.import_module(f"games.{mod_info.name}")
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, GameModule)
                and obj is not GameModule
                and obj.__module__ == module.__name__
                and obj.slash_command
            ):
                instance = obj(bot)
                instance.register(bot.tree)
                loaded.append(instance)
    return loaded
