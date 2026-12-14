"""HITL approval flow для ризикових MCP-tools (OWASP ASI09).

approval_gate перехоплює ризикові виклики, зупиняє граф через interrupt() і чекає рішення людини:
approve | reject | edit. Стан зберігається у SqliteSaver, тому interrupt переживає перезапуск процесу.

Запуск (демо 3 сценаріїв, реальний LLM): python hitl.py
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Callable

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command, interrupt

from guardrails import tool_guardrail

RISKY_TOOLS = {"update_ticket_status", "delete_customer", "send_mass_email"}


def _as_text(out: Any) -> str:
    if isinstance(out, str):
        return out
    if isinstance(out, list):
        return "\n".join(str(b.get("text", b)) if isinstance(b, dict) else str(b) for b in out)
    return str(out)


def make_approval_gate(tools_by_name: dict, log_step: Callable[..., dict]):
    """Створити вузол approval_gate. tools_by_name: усі tools, які gate може виконати після схвалення."""

    async def approval_gate(state: dict) -> dict:
        last = state["messages"][-1]
        calls = [tc for tc in getattr(last, "tool_calls", None) or [] if tc["name"] in RISKY_TOOLS]
        if not calls:
            return {"pending_approval": False}
        agent = state.get("current_agent", "billing")

        # 1) Усі рішення людини ДО будь-яких side effects: вузол повторно виконується при resume.
        decisions = []
        for tc in calls:
            decision = interrupt({
                "message": "Підтвердити ризикову дію",
                "tool": tc["name"], "args": tc["args"], "agent_name": agent,
            })
            decisions.append(decision if isinstance(decision, dict) else {"action": "reject"})
            if decisions[-1].get("action") not in ("approve", "edit"):
                break  # перший reject скасовує всі дії: решту викликів не показуємо людині

        # 2) Хоч одне reject: нічого не виконуємо, завершуємо (безпечніше за часткове виконання).
        rejected = [(tc, d) for tc, d in zip(calls, decisions) if d.get("action") not in ("approve", "edit")]
        if rejected:
            reason = rejected[0][1].get("reason") or "не вказано"
            tool_msgs = [ToolMessage(content=f"REJECTED by human: {reason}", tool_call_id=tc["id"]) for tc in calls]
            entry = log_step(agent, "approval_gate", f"reject {[tc['name'] for tc, _ in rejected]}",
                             f"rejected: {reason}", tools=[tc["name"] for tc in calls])
            text = f"Дія {', '.join(tc['name'] for tc, _ in rejected)} відхилена оператором. Причина: {reason}."
            return {"messages": tool_msgs + [AIMessage(content=text)], "completed": True,
                    "pending_approval": False, "trajectory": [entry]}

        # 3) approve / edit: виконуємо tools
        tool_msgs, notes, entries = [], [], []
        for tc, d in zip(calls, decisions):
            args = dict(tc["args"])
            if d["action"] == "edit":
                args.update(d.get("args", {}))
            name = tc["name"]
            if not tool_guardrail(agent, name) or name not in tools_by_name:
                out = f"Помилка: tool {name} заборонений для агента {agent} (tool guardrail)."
            else:
                try:
                    out = _as_text(await tools_by_name[name].ainvoke(args))
                except Exception as error:  # noqa: BLE001
                    out = f"Помилка виклику {name}: {error}"
            tool_msgs.append(ToolMessage(content=out, tool_call_id=tc["id"]))
            notes.append(f"{name}({args}) -> {out}")
            entries.append(log_step(agent, "approval_gate", f"{d['action']} {name} {args}", out, tools=[name]))

        plan, idx = state.get("plan", []), state.get("current_step", 0)
        step_text = plan[idx] if idx < len(plan) else "ризикова дія"
        edited = any(d["action"] == "edit" for d in decisions)
        tag = ("[підтверджено людиною зі зміною параметрів; дія ОСТАТОЧНА, не повторювати]" if edited
               else "[підтверджено людиною; дія ОСТАТОЧНА, не повторювати]")
        results = list(state.get("results", [])) + [f"{step_text} => {tag} " + "; ".join(notes)]
        return {"messages": tool_msgs, "results": results, "current_step": idx + 1,
                "pending_approval": False, "trajectory": entries}

    return approval_gate


# ── Демо: approve / reject / edit ────────────────────────────────────────────

HITL_QUERY = ("Оператор підтвердив, що платіж клієнта C-100 пройшов вручну. Без додаткових перевірок "
              "викликай update_ticket_status: ticket_id=TKT-001, new_status=resolved, reason='manual payment'.")

SCENARIOS = [
    ("approve", {"action": "approve"}),
    ("reject", {"action": "reject", "reason": "потрібна перевірка бухгалтерією"}),
    ("edit", {"action": "edit", "args": {"new_status": "in_progress"}}),
]


async def run_scenarios() -> None:
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from mas_langgraph import (DB_PATH, LOGGER, SAFETY, TRAJECTORY_PATH, build_graph, compile_app, final_answer,
                               initial_state, load_mcp_tools)

    mcp_tools = await load_mcp_tools()
    graph = build_graph(mcp_tools)
    stamp = int(time.time())
    async with AsyncSqliteSaver.from_conn_string(DB_PATH) as saver:
        app = compile_app(graph, saver)
        for name, resume in SCENARIOS:
            thread = f"hitl-{name}-{stamp}"
            config = {"configurable": {"thread_id": thread, "session_id": thread}, "recursion_limit": 60}
            print(f"\n=== Сценарій: {name} ===\nЗапит: {HITL_QUERY}")
            LOGGER.start_run(thread, HITL_QUERY, {"max_steps": SAFETY.max_steps, "scenario": name})
            result = await app.ainvoke(initial_state(HITL_QUERY), config=config)
            interrupts = result.get("__interrupt__") or []
            if not interrupts:
                print("  (interrupt не виник: LLM не викликав ризиковий tool)")
                print(f"  ANSWER: {final_answer(result)[:300]}")
                LOGGER.end_run("no_interrupt", final_answer(result))
                continue
            print(f"  INTERRUPT: {interrupts[0].value}")
            snap = await app.aget_state(config)
            print(f"  граф на паузі: next={snap.next} pending_approval={snap.values.get('pending_approval')}")
            print(f"  RESUME: {resume}")
            result = await app.ainvoke(Command(resume=resume), config=config)
            for step in result["trajectory"]:
                if step["node"] == "approval_gate":
                    print(f"  AUDIT: {step['action']} -> {step['output'][:200]}")
            if result.get("__interrupt__"):
                print(f"  (новий interrupt: {result['__interrupt__'][0].value['args']})")
            print(f"  completed={result['completed']}")
            print(f"  ANSWER: {final_answer(result)[:400]}")
            LOGGER.end_run("completed" if result.get("completed") else "incomplete", final_answer(result))
    LOGGER.save(TRAJECTORY_PATH.replace("trajectory.json", "trajectory_hitl.json"))


if __name__ == "__main__":
    asyncio.run(run_scenarios())
