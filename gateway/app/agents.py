"""
A2A Agent Registry — register, list, and look up agent cards.
"""

from __future__ import annotations

import threading

from .models import AgentCard


class AgentRegistry:
    """Thread-safe in-memory registry of A2A agents."""

    def __init__(self):
        self._agents: dict[str, AgentCard] = {}
        self._lock = threading.Lock()

    def register(self, card: AgentCard) -> AgentCard:
        with self._lock:
            self._agents[card.id] = card
        return card

    def unregister(self, agent_id: str) -> bool:
        with self._lock:
            if agent_id in self._agents:
                del self._agents[agent_id]
                return True
        return False

    def get(self, agent_id: str) -> AgentCard | None:
        with self._lock:
            return self._agents.get(agent_id)

    def list_all(self) -> list[AgentCard]:
        with self._lock:
            return list(self._agents.values())

    def search(self, method: str | None = None, name: str | None = None) -> list[AgentCard]:
        with self._lock:
            results = list(self._agents.values())
            if method:
                results = [a for a in results if method in a.methods]
            if name:
                results = [a for a in results if name.lower() in a.name.lower()]
            return results


# Singleton
agent_registry = AgentRegistry()
