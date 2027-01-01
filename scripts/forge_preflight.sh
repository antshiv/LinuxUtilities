#!/bin/bash
# Fixed CI entry point, mounted read-only into the private CKE sandbox.
set -euo pipefail
base=$1
head=$2
job=$3
git init -q -b main
git update-ref refs/heads/main "$head"
git read-tree HEAD
git merge-base --is-ancestor "$base" HEAD
case "$job" in
    boundary)
        python scripts/validate_change_metadata.py pr --body-file /review/body
        python scripts/validate_change_metadata.py commits --base "$base" --head HEAD
        python scripts/check_execution_boundary.py "$base" HEAD --body-file /review/body
        python scripts/check_external_runtime_evidence.py "$base" HEAD
        python scripts/check_openmp_policy.py "$base" HEAD
        ;;
    phase-delta)
        python - "$base" <<'PY'
import json
from pathlib import Path
import subprocess
import sys

# Exercise new/modified declarations, without certifying unrelated providers.
folder = Path("version/v8/regression")
nodes = set()
for kind in ("selection", "reduction"):
    path = folder / f"{kind}_replays.tsv"
    previous = subprocess.check_output(["git", "show", f"{sys.argv[1]}:{path}"], text=True)
    for line in set(path.read_text().splitlines()) - set(previous.splitlines()):
        nodes.add(line.split("\t")[-1])
if not nodes:
    print("No new phase declarations")
    sys.exit(0)
registered = json.loads((folder / "provider_consumers.json").read_text())
if any(not n.startswith("tests/") or n not in registered for n in nodes):
    sys.exit("Unregistered phase consumer")
actual = json.loads(subprocess.check_output(
    [sys.executable, "scripts/check_provider_consumers.py", "--record", *sorted(nodes)], text=True))
for node in nodes:
    if set(actual.get(node, ())) != set(registered[node]):
        sys.exit(f"Changed provider set for {node}")
report = json.loads(Path("build/coverage/contract-replays.json").read_text())
if report["revision"] != subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip():
    sys.exit("Replay revision mismatch")
if {r["test"] for r in report["results"] if r["passed"]} != nodes or not all(
        r["passed"] for r in report["results"]):
    sys.exit("Missing phase evidence")
print(len(report["results"]), "passing phase results from", len(nodes), "consumers")
PY
        ;;
    providers)
        git show "$base:scripts/check_kernel_representation.py" >/tmp/representation.py
        python -I -S /tmp/representation.py "$base" HEAD --out build/coverage/standards
        if ! cmp -s /tmp/representation.py scripts/check_kernel_representation.py; then
            python -I -S scripts/check_kernel_representation.py "$base" HEAD --out build/coverage/standards/proposed
        fi
        python scripts/coverage_standards.py --out build/coverage/standards
        ;;
    generated-prefill)
        python -m pytest -q tests/test_v8_generated_prefill_bindings.py
        ;;
    compiler|compiler-core)
        python version/v8/scripts/audit_dsl_policy_v8.py
        python -m pytest -q tests/test_v8_dsl_policy.py tests/test_v8_dsl_family_neutrality.py             tests/test_v8_circuit_interface_validation.py tests/test_v8_provider_consumer_gate.py
        # Compiler staging exposes this test as a separate required status.
        if [[ "$job" == compiler-core ]]; then exit 0; fi
        # Support older CKE bases during rollout. Once present on the base,
        # deleting the emitted-C regression must fail the compiler job.
        regression=tests/test_v8_generated_prefill_bindings.py
        if git cat-file -e "$base:$regression" 2>/dev/null || git cat-file -e "HEAD:$regression" 2>/dev/null; then
            python -m pytest -q "$regression"
        fi
        ;;
    native-server)
        export PYTHONPATH=/data/cke/merge2025r/usr/share/cke-server-tests
        python version/v8/scripts/build_serving_coverage_inventory_v8.py --check
        policy=server/tests/native_launch_policy.py
        revision=$base
        if ! git cat-file -e "$base:$policy" 2>/dev/null; then revision=HEAD; fi
        git show "$revision:$policy" >/tmp/launch-policy.py
        python -I -S /tmp/launch-policy.py "$base" HEAD
        make -j3 ck-host-v8 CK_HOST_CFLAGS="-I/usr/include" CK_HOST_LIBS="-lmicrohttpd -ljson-c"
        test -x build/ck-host-v8
        python -m pytest -q server/tests/test_native_responses.py server/tests/test_python_server_freeze.py server/tests/test_serving_boundaries.py
        ;;
    gradients)
        python version/v8/scripts/build_training_capability_ledger_v8.py --check
        python -m pytest -q tests/test_v8_training_workflow.py tests/test_v8_training_capability_ledger.py
        ;;
    *) exit 2 ;;
esac
