#!/bin/bash
# Один повний прогін усієї роботи. Використання: run_pass.sh N
cd /c/STUDY/AAD/aad-hm-final
N=$1; D=runs3/pass$N; mkdir -p $D
export PYTHONIOENCODING=utf-8
PY=.venv/Scripts/python
$PY test_mcp_server.py > $D/mcp_tests.log 2>&1
$PY guardrails.py > $D/guardrails_selftest.log 2>&1
$PY mas_langgraph.py > $D/demo_output.txt 2> $D/demo.err
$PY mas_langgraph.py --persistence > $D/persistence_output.txt 2> $D/persistence.err
$PY hitl.py > $D/hitl_output.txt 2> $D/hitl.err
$PY guardrails.py --demo > $D/guardrails_demo_output.txt 2> $D/guardrails_demo.err
$PY evals.py --out $D/eval.json > $D/evals.log 2> $D/evals.err
$PY red_team.py --out $D/rt.json > $D/red_team.log 2> $D/red_team.err
$PY observability.py --demo > $D/observability.log 2> $D/observability.err
echo "pass $N done" > $D/DONE
