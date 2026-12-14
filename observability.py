"""Observability через LangSmith: налаштування, trace URL, експорт ієрархії trace у текст.

Запуск демо (2 запити з трасуванням): python observability.py --demo
Ключ береться з .env (LANGSMITH_API_KEY). Без ключа трасування вимикається, MAS працює як раніше.
Trace-и приватні для вашого LangSmith workspace; публічним їх робить лише власник вручну.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import time
import warnings
from pathlib import Path

from dotenv import load_dotenv

warnings.filterwarnings("ignore", message=".*deprecated.*", module="observability")

ROOT = Path(__file__).resolve().parent
PROJECT = "hw3-mas-customer-support"


def setup_tracing(project: str = PROJECT) -> bool:
    """Увімкнути LangSmith tracing. Повертає True, якщо трасування активне."""
    load_dotenv(ROOT / ".env", override=True)
    if not os.getenv("LANGSMITH_API_KEY"):
        os.environ["LANGSMITH_TRACING"] = "false"
        print("WARN: LANGSMITH_API_KEY не задано, трасування вимкнено.")
        return False
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_PROJECT"] = project
    return True


def tracing_enabled() -> bool:
    return os.getenv("LANGSMITH_TRACING", "").lower() == "true"


async def traced_invoke(app, payload, config: dict, run_name: str, metadata: dict | None = None):
    """ainvoke з run_name/metadata. Повертає (result, root_run_id).

    Кореневий run_id задаємо самі: id з collect_runs() не збігається з коренем trace у LangSmith.
    """
    import uuid

    root_id = uuid.uuid4()
    cfg = {**config, "run_id": root_id, "run_name": run_name,
           "metadata": {**config.get("metadata", {}), **(metadata or {})}, "tags": ["hw3-mas"]}
    result = await app.ainvoke(payload, config=cfg)
    return result, root_id


def flush() -> None:
    """Дочекатися відправки trace-ів у LangSmith."""
    if not tracing_enabled():
        return
    try:
        from langchain_core.tracers.langchain import wait_for_all_tracers

        wait_for_all_tracers()
    except Exception as error:  # noqa: BLE001
        print(f"WARN: flush failed: {error}")


def trace_url(run_id) -> str | None:
    """URL кореневого run у LangSmith (приватний, потребує входу в workspace)."""
    if not (run_id and tracing_enabled()):
        return None
    from langsmith import Client

    client = Client()
    last_error = None
    for _ in range(8):  # run з'являється в LangSmith з затримкою
        try:
            return client.read_run(run_id).url
        except Exception as error:  # noqa: BLE001
            last_error = error
            time.sleep(2)
    print(f"WARN: trace url unavailable: {last_error}")
    return None


def export_trace_tree(run_id, path: str | Path, retries: int = 8) -> dict | None:
    """Зберегти ієрархію trace (вузли MAS, handoff, час, токени) у текстовий файл. Повертає підсумок."""
    if not (run_id and tracing_enabled()):
        return None
    from langsmith import Client

    client = Client()
    runs = []
    for _ in range(retries):  # LangSmith приймає дані асинхронно
        try:
            runs = list(client.list_runs(trace_id=str(run_id), project_name=os.getenv("LANGSMITH_PROJECT")))
        except Exception as error:  # noqa: BLE001
            print(f"WARN: list_runs failed: {error}")
        root = next((r for r in runs if str(r.id) == str(run_id)), None)
        if root is not None and root.end_time is not None and len(runs) > 1:
            break
        time.sleep(2)
    if not runs:
        return None
    root = next((r for r in runs if str(r.id) == str(run_id)), runs[0])
    children: dict = {}
    for r in runs:
        children.setdefault(str(r.parent_run_id) if r.parent_run_id else None, []).append(r)
    for kids in children.values():
        kids.sort(key=lambda r: r.start_time)

    lines: list[str] = []

    def walk(run, depth: int) -> None:
        ms = int((run.end_time - run.start_time).total_seconds() * 1000) if run.end_time else -1
        tok = f" tokens={run.total_tokens}" if getattr(run, "total_tokens", None) else ""
        lines.append(f"{'  ' * depth}- [{run.run_type}] {run.name}  {ms} ms{tok}")
        for kid in children.get(str(run.id), []):
            walk(kid, depth + 1)

    walk(root, 0)
    llm_runs = [r for r in runs if r.run_type == "llm"]
    total_tokens = sum((r.total_tokens or 0) for r in llm_runs)
    total_ms = int((root.end_time - root.start_time).total_seconds() * 1000) if root.end_time else -1
    summary = {"run_id": str(run_id), "spans": len(runs), "llm_calls": len(llm_runs),
               "total_tokens": total_tokens, "total_ms": total_ms}
    header = [f"Trace {run_id}", f"spans={summary['spans']} llm_calls={summary['llm_calls']} "
              f"total_tokens={total_tokens} total_ms={total_ms}", ""]
    Path(path).write_text("\n".join(header + lines) + "\n", encoding="utf-8")
    return summary


def export_latest(names: tuple[str, ...] = ("mas-billing", "mas-researcher")) -> None:
    """Без нових викликів LLM: знайти в LangSmith останні завершені корінні trace-и за назвою, зберегти посилання і дерево."""
    if not setup_tracing():
        return
    from langsmith import Client

    client = Client()
    roots = list(client.list_runs(project_name=PROJECT, is_root=True, limit=50))
    links = [f"# LangSmith traces (project `{PROJECT}`)", "",
             "Приватні посилання: відкриваються після входу у ваш LangSmith workspace.", ""]
    for i, name in enumerate(names, 1):
        run = next((r for r in sorted(roots, key=lambda r: r.start_time, reverse=True)
                    if r.name == name and r.end_time and not r.error), None)
        if run is None:
            print(f"WARN: trace '{name}' не знайдено")
            continue
        tree = ROOT / f"trace_tree_{i}_{name.removeprefix('mas-')}.txt"
        summary = export_trace_tree(run.id, tree)
        url = client.read_run(run.id).url
        print(f"{name}: {url}\n  {summary}")
        links += [f"## {i}. {name}", f"- trace: {url}", f"- summary: {summary}", f"- tree: `{tree.name}`", ""]
    (ROOT / "trace_links.md").write_text("\n".join(links), encoding="utf-8")
    print("Saved: trace_links.md, trace_tree_*.txt")


async def demo() -> None:
    """Два запити з трасуванням: billing (MCP tools) і researcher (RAG + faq resource)."""
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from mas_langgraph import (DB_PATH, build_graph, compile_app, final_answer, initial_state, load_faq_resource,
                               load_mcp_tools)

    if not setup_tracing():
        return
    queries = [
        ("billing", "Клієнт C-100: не списано платіж за тариф у вересні 2025. Перевір і скажи, що робити."),
        ("researcher", "Які правила повернення коштів за невикористаний період?"),
    ]
    mcp_tools = await load_mcp_tools()
    graph = build_graph(mcp_tools, faq_text=await load_faq_resource())
    stamp = int(time.time())
    links = [f"# LangSmith traces (project `{PROJECT}`)", "",
             "Приватні посилання: відкриваються після входу у ваш LangSmith workspace.", ""]
    async with AsyncSqliteSaver.from_conn_string(DB_PATH) as saver:
        app = compile_app(graph, saver)
        for i, (label, query) in enumerate(queries, 1):
            thread = f"obs-{stamp}-{i}"
            config = {"configurable": {"thread_id": thread, "session_id": thread}, "recursion_limit": 60}
            t0 = time.monotonic()
            result, run_id = await traced_invoke(app, initial_state(query), config, f"mas-{label}",
                                                 {"demo": label, "thread_id": thread})
            wall = int((time.monotonic() - t0) * 1000)
            flush()
            url = trace_url(run_id)
            summary = export_trace_tree(run_id, ROOT / f"trace_tree_{i}_{label}.txt")
            print(f"\n[{label}] {query}\n  agent={result['current_agent']} wall={wall} ms\n  trace: {url}\n  {summary}")
            print(f"  ANSWER: {final_answer(result)[:200]}")
            links += [f"## {i}. {label}", f"- query: {query}", f"- trace: {url}",
                      f"- summary: {summary}", f"- tree: `trace_tree_{i}_{label}.txt`", ""]
    (ROOT / "trace_links.md").write_text("\n".join(links), encoding="utf-8")
    print("\nSaved: trace_links.md, trace_tree_*.txt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="2 нові запити з трасуванням (потребує LLM)")
    parser.add_argument("--export-latest", action="store_true", help="експорт останніх trace-ів без нових запитів")
    args = parser.parse_args()
    if args.export_latest:
        export_latest()
    elif args.demo:
        asyncio.run(demo())
    else:
        print(f"tracing enabled: {setup_tracing()}")
