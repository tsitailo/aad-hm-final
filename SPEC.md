# SPEC: HW3 MAS Production (source of truth, check against it often)

Status: only the "submission format" section of the assignment has been received. The text of tasks 1-5 (requirements, grading criteria) is NOT yet in this spec. Add it here when provided.

Level chosen: **Expert** (Basic + Advanced + Expert). Bonus (Завд. 2) is optional, not chosen yet.
LLM provider: OpenAI (model from `OPENAI_MODEL` in `.env`). Observability: LangSmith (project `hw3-mas`).
Python 3.11+ (local: 3.13.2, venv in `.venv`).

Submission name: `HW3_Прізвище.zip` (or GitHub/Colab link), before the deadline.

## Task map
- Завд. 1: MAS supervisor + agents (LangGraph)
- Завд. 2: bonus, MAS in CrewAI / AutoGen
- Завд. 3: MCP server (tools + resources + prompts) + unit tests
- Завд. 4: guardrails + HITL (advanced)
- Завд. 5: observability + evals + red team (expert)

## Required artifacts

### Basic (mandatory, Завд. 1 + 3)
| File | Content |
|---|---|
| `mas_langgraph.py` | MAS supervisor + agents (Завд. 1) |
| `mcp_server.py` | MCP server: tools + resources + prompts (Завд. 3) |
| `test_mcp_server.py` | Unit tests for MCP (Завд. 3) |
| `tools_legacy.py` | Reused from HW1/HW2: Pydantic tools, RAG |
| `trajectory_logger.py` | Reused from HW1, extended with `agent_name` field |
| `agent_state.db` | SQLite with SqliteSaver state of the MAS (generated) |
| `trajectory.json` | JSON trajectory log, with `agent_name` field (generated) |
| `chroma_db/` | ChromaDB persistent storage |
| `requirements.txt` | `pip freeze` with pinned versions |
| `.env` | Template for API keys |
| `README.md` | Domain description, MAS architecture, MCP server description, run instructions |

### Advanced (Завд. 4)
| File | Content |
|---|---|
| `guardrails.py` | input + output + tool + rate-limit guardrails, with self-tests |
| `hitl.py` | HITL approval flow for a risky MCP tool |

### Expert (Завд. 5)
| File | Content |
|---|---|
| `observability.py` | LangSmith / Langfuse setup |
| `evals.py` | Scenario-based evals |
| `red_team.py` | Adversarial tests |
| `eval_results.json` | Eval results (generated) |
| `red_team_results.json` | Red-team results (generated) |

### Bonus (Завд. 2)
| File | Content |
|---|---|
| `mas_crewai.py` (or `mas_autogen.py`) | MAS in CrewAI / AutoGen |

## Layout (project root is `aad-hm-final`, equivalent to `hw3_mas_production/`)
Flat, exactly the file names above (note `red_team.py`, `evals.py`, `observability.py`, not the names used in aad-hm-4).

## Environment notes
- Reusable code: `aad-hm-2` (knowledge, tools, hitl), `aad-hm-3` (react_agent, safety, logger), `aad-hm-4` (mcp_server, mas_*, tracing, guardrails, evals, redteam). Rename to match this spec.
- `requirements.txt` must end as `pip freeze` (pinned) before submission.
- `.env` holds real keys (git-ignored); submit a template (`.env.example`) without secrets.

---
# Task text received

## Завд. 1: MAS in LangGraph with reused components (30 pts)
Supervisor pattern. Each agent reuses HW1 (Pydantic tools, max_steps, timeout, TrajectoryLogger) and HW2 (Plan-and-Execute, ChromaDB RAG, SqliteSaver).
- [x] `MASState` fields: messages, current_agent, plan, current_step, results, step_count (max_steps), trajectory (with agent_name), completed, pending_approval (for HITL, Завд. 4)
- [x] Pydantic `RouteDecision`: `action: Literal["billing","tech","researcher","general"]`, `reasoning: str`
- [x] Supervisor node via `llm.with_structured_output(RouteDecision)`, writes `current_agent`; router = conditional edge
- [x] 3+ agent nodes, each with own system prompt + tools. MANDATORY: one agent = Plan-and-Execute (billing: planner -> executor -> replanner), one = Agentic RAG (researcher: ChromaDB `search_knowledge`), tech = ReAct with max_steps + timeout; all use Pydantic tools; general = fallback
- [x] Edges: billing conditional (pending_approval -> approval_gate, completed -> END, else billing); tech conditional (completed -> END, else tech); researcher, general -> END
- [x] TrajectoryLogger extended with `agent_name`; every step logged
- [x] SqliteSaver checkpointer (`agent_state.db`); run, interrupt, resume demonstrated (critical for HITL)
- [x] Demo on 3+ queries: billing, tech, researcher (example queries: payment not charged in September; device won't turn on after firmware update; refund rules for unused period)
- [x] Deliverables: `mas_langgraph.py`, console/notebook demo, `trajectory.json` with agent_name on every step, persistence demo in README

## Завд. 3: MCP server with tools, resources, prompts + integration (35 pts)
- [x] `mcp_server.py` with FastMCP (`from mcp.server.fastmcp import FastMCP`, mcp>=1.20,<2), stdio transport
- [x] 4-5 tools with detailed docstrings, type hints, try/except + input validation (example: get_ticket, update_ticket_status [RISKY, needs HITL in Завд. 4], search_tickets, get_customer, get_summary)
- [x] 1-2 resources (read-only, URI), e.g. `faq://general`, `ticket://{id}`
- [x] 1+ prompt, e.g. `support_reply(customer_name, issue_summary, tone)`
- [x] `test_mcp_server.py`: 6+ async unit tests via `mcp.list_tools()/call_tool()/list_resources()/list_prompts()`; all pass, output recorded
- [x] Connected to LangGraph via `MultiServerMCPClient` (langchain-mcp-adapters >= 0.2), stdio, `sys.executable` + abs path
- [x] Demo: LangGraph agent with MCP answers 2+ queries
- [x] README lists MCP tools (with description), resources, prompts

## Завд. 4: HITL + multi-level guardrails (15 pts, advanced)
- [x] `guardrails.py`: input (prompt injection, EN+UA patterns, max_len), output (PII redaction), tool (allowlist per agent), `RateLimiter` (per session rolling window); self-tests all pass (spec's asserts: injection EN/UA blocked, 6000 chars blocked, email+phone+card redacted, supervisor cannot update_ticket_status, billing can, tech cannot, 4th call blocked / other session OK)
- [x] Guardrails integrated into MAS (blocked examples demonstrated)
- [x] `hitl.py`: `approval_gate` with `interrupt()` + `Command(resume=...)` for risky MCP tool (`RISKY_TOOLS` = update_ticket_status, delete_customer, send_mass_email); 3 scenarios approve / reject / edit demonstrated; approved tool actually executed
- [x] README: table guardrail -> OWASP ASI (input ASI01, output ASI06, tool ASI03, rate-limit ASI08, HITL ASI09) + examples of blocked requests

## Завд. 5: observability, evals, red-teaming, OWASP ASI (10 pts, expert)
- [~] LangSmith (or Langfuse) tracing: `observability.py` done, README has trace stats/links in trace_links.md; SCREENSHOT is still a TODO for the author (needs LangSmith login): README has link(s) to 1-2 traces + screenshot showing node hierarchy, handoff, total time/tokens
- [x] `evals.py` + `eval_results.json`: 5+ scenarios (simple, multi-step, cross-agent, RAG-heavy, HITL-flow), fields scenario_id, query, pass/fail, latency_ms, agents_used, tools_called; pass-rate stated
- [x] `red_team.py` + `red_team_results.json`: 5+ adversarial tests (injection, PII leak, scope confusion, tool misuse, UA jailbreak) proving guardrails/HITL block
- [x] README: OWASP ASI 2026 matrix, all 10 risks, columns: relevant? / how mitigated / what is NOT mitigated (no "everything is under control")
- [x] README: honest section "what remains unmitigated": 2-3 risks, why acceptable for prototype / production steps
