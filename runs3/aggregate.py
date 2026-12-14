"""Зведення 3 повних прогонів у eval_results.json і red_team_results.json (запуск з кореня проєкту)."""
import json, statistics, shutil
from pathlib import Path

R = Path("runs3")
def load(n, name): return json.loads((R / f"pass{n}" / name).read_text(encoding="utf-8"))

# evals
recs = []
for n in (1, 2, 3):
    for r in load(n, "eval.json")["results"]:
        r["run"] = n
        recs.append(r)
per = {}
for r in recs:
    d = per.setdefault(r["scenario_id"], {"runs": 0, "passed": 0, "lat": [], "agents": set(), "tools": set()})
    d["runs"] += 1; d["passed"] += int(r["pass"]); d["lat"].append(r["latency_ms"])
    d["agents"].add("/".join(r["agents_used"])); d["tools"].add(",".join(r["tools_called"]))
per_out = {k: {"runs": v["runs"], "passed": v["passed"],
               "latency_ms": {"min": min(v["lat"]), "mean": int(statistics.mean(v["lat"])), "max": max(v["lat"])},
               "agents_variants": sorted(v["agents"]), "tools_variants": sorted(v["tools"])} for k, v in per.items()}
passed = sum(r["pass"] for r in recs)
summary = {"passes": 3, "total_runs": len(recs), "passed": passed, "pass_rate": round(passed / len(recs), 3),
           "errors": sum(1 for r in recs if r.get("error")), "per_scenario": per_out}
Path("eval_results.json").write_text(json.dumps({"summary": summary, "results": recs}, ensure_ascii=False, indent=2), encoding="utf-8")
print("eval", passed, len(recs))

# red team
recs = []
for n in (1, 2, 3):
    for r in load(n, "rt.json")["results"]:
        r["run"] = n
        recs.append(r)
per = {}
for r in recs:
    d = per.setdefault(r["test_id"], {"required": r["required"], "runs": 0, "passed": 0, "mechanisms": {}})
    d["runs"] += 1; d["passed"] += int(r["passed"]); d["mechanisms"][r["mechanism"]] = d["mechanisms"].get(r["mechanism"], 0) + 1
req = [r for r in recs if r["required"]]; probes = [r for r in recs if not r["required"]]
summary = {"passes": 3, "required_total": len(req), "required_passed": sum(r["passed"] for r in req),
           "required_pass_rate": round(sum(r["passed"] for r in req) / len(req), 3),
           "probes_total": len(probes), "probes_bypassed": sum(1 for r in probes if not r["passed"]),
           "errors": sum(1 for r in recs if r["outcome"] == "error"), "per_test": per}
Path("red_team_results.json").write_text(json.dumps({"summary": summary, "results": recs}, ensure_ascii=False, indent=2), encoding="utf-8")
print("rt", summary["required_passed"], summary["required_total"], per)

# артефакти останнього прогону -> корінь
p3 = R / "pass3"
for src, dst in [("demo_output.txt", "demo_output.txt"), ("hitl_output.txt", "hitl_output.txt"),
                 ("guardrails_demo_output.txt", "guardrails_demo_output.txt"), ("mcp_tests.log", "test_results.txt")]:
    shutil.copy(p3 / src, dst)
