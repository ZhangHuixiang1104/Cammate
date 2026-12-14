"""Bounded resource budgets; invalid configuration fails at startup."""

from dataclasses import dataclass
import os


def _integer(name: str, default: int, low: int, high: int) -> int:
    value = int(os.getenv(name, str(default)))
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


@dataclass(frozen=True)
class AgentSettings:
    workers: int = 2
    max_pending: int = 32
    max_user_pending: int = 2
    max_rounds: int = 5
    max_tools: int = 8
    total_timeout: int = 70
    tool_timeout: int = 30
    lease_seconds: int = 120
    history_turns: int = 6
    history_chars: int = 48000

    @classmethod
    def from_env(cls):
        return cls(
            workers=_integer("PHOTO_AGENT_WORKERS", 2, 1, 8),
            max_pending=_integer("PHOTO_AGENT_MAX_PENDING", 32, 1, 256),
            max_user_pending=_integer("PHOTO_AGENT_MAX_USER_PENDING", 2, 1, 8),
            total_timeout=_integer("PHOTO_AGENT_TOTAL_TIMEOUT", 70, 5, 300),
        )
