"""Tracks which channels have an active game so games don't stomp each other."""
from __future__ import annotations

from typing import Optional

from .game_base import GameSession


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[int, tuple[str, GameSession]] = {}

    def active(self, channel_id: int) -> Optional[tuple[str, GameSession]]:
        return self._sessions.get(channel_id)

    def start(self, channel_id: int, game_name: str, session: GameSession) -> None:
        self._sessions[channel_id] = (game_name, session)

    def end(self, channel_id: int) -> None:
        self._sessions.pop(channel_id, None)
