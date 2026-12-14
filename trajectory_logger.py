"""JSON-логування траєкторії MAS у trajectory.json. Розширено полем agent_name (ДЗ1 -> ДЗ3)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

MAX_FIELD_LEN = 500


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _clip(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= MAX_FIELD_LEN:
        return text
    return text[:MAX_FIELD_LEN] + "…[truncated]"


class TrajectoryLogger:
    """Кілька запусків в одному файлі. Кожен крок: вузол, вхід, вихід, tools, час."""

    def __init__(self) -> None:
        self.runs: list[dict] = []
        self._current: dict | None = None
        self._run_start = 0.0

    def start_run(self, run_id: str, query: str, config: dict | None = None) -> None:
        self._run_start = time.monotonic()
        self._current = {
            "run_id": run_id,
            "query": query,
            "config": config or {},
            "started_at": _now_iso(),
            "steps": [],
        }
        self.runs.append(self._current)

    def end_run(self, stop_reason: str | None, final_answer: Any) -> None:
        if self._current is None:
            return
        self._current.update({
            "finished_at": _now_iso(),
            "total_steps": len(self._current["steps"]),
            "total_time_ms": int((time.monotonic() - self._run_start) * 1000),
            "stop_reason": stop_reason,
            "final_answer": final_answer,
        })
        self._current = None

    def log_step(
        self,
        node: str,
        input_data: Any,
        output_data: Any,
        tool_calls: list | None = None,
        duration_ms: int = 0,
        extra: dict | None = None,
        agent_name: str = "unknown",
    ) -> None:
        if self._current is None:
            self.start_run("adhoc", "")
        steps = self._current["steps"]
        entry = {
            "step_number": len(steps) + 1,
            "agent_name": agent_name,
            "node_name": node,
            "input": _clip(input_data),
            "output": _clip(output_data),
            "tool_calls": tool_calls or [],
            "timestamp": _now_iso(),
            "duration_ms": duration_ms,
            "elapsed_ms": int((time.monotonic() - self._run_start) * 1000),
        }
        if extra:
            entry.update(extra)
        steps.append(entry)
        names = ", ".join(tc.get("name", "?") for tc in entry["tool_calls"]) or "-"
        print(f"    [{entry['step_number']:>2}] {agent_name:<10} {node:<12} {duration_ms:>6} ms  tools: {names}")

    def save(self, filepath: str) -> None:
        data = {
            "generated_at": _now_iso(),
            "total_runs": len(self.runs),
            "total_steps": sum(len(run["steps"]) for run in self.runs),
            "runs": self.runs,
        }
        with open(filepath, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2, default=str)
        print(f"Trajectory saved: {filepath} ({data['total_runs']} runs, {data['total_steps']} steps)")
