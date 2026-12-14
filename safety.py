"""Захисні механізми ReAct-агента: max_steps, timeout, детекція повторів."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Literal

StopReason = Literal["max_steps", "timeout", "loop_detected", "awaiting_approval"]


@dataclass(frozen=True)
class SafetyConfig:
    """Ліміти одного запуску ReAct.

    max_steps — скільки разів вузол agent має право викликати LLM.
    timeout_seconds — загальний час запуску за time.monotonic().
    max_repeats — скільки однакових викликів поспіль вважаються зацикленням.
    """

    max_steps: int = 10
    timeout_seconds: float = 120.0
    max_repeats: int = 3


class LoopDetector:
    """Однаковий tool call (назва + аргументи) кілька разів поспіль."""

    def __init__(self, max_repeats: int = 3):
        self.max_repeats = max_repeats
        self.recent_calls: list[str] = []

    @staticmethod
    def _hash(tool_name: str, args: dict) -> str:
        payload = f"{tool_name}:{json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)}"
        return hashlib.md5(payload.encode()).hexdigest()

    def check(self, tool_name: str, args: dict) -> bool:
        """Зареєструвати виклик. True, якщо останні max_repeats хеші збігаються."""
        self.recent_calls.append(self._hash(tool_name, args or {}))
        if len(self.recent_calls) < self.max_repeats:
            return False
        last = self.recent_calls[-self.max_repeats :]
        return len(set(last)) == 1

    def reset(self) -> None:
        self.recent_calls.clear()


@dataclass
class RunGuard:
    """Стан лімітів для одного запуску. У графі ті самі перевірки лежать у state."""

    config: SafetyConfig
    start: float = field(default_factory=time.monotonic)
    loop_detector: LoopDetector = field(init=False)

    def __post_init__(self) -> None:
        self.loop_detector = LoopDetector(self.config.max_repeats)

    def elapsed(self) -> float:
        return time.monotonic() - self.start

    def is_timed_out(self) -> bool:
        return self.elapsed() >= self.config.timeout_seconds

    def is_step_limit_reached(self, step_count: int) -> bool:
        return step_count >= self.config.max_steps
