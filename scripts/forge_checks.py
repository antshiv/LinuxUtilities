#!/usr/bin/env python3
"""Poll trusted local Gitea PRs and publish SHA-specific, private CKE checks."""
import hashlib
import json
import os
import re
import subprocess
import time

JOBS = ("boundary", "phase-delta", "providers", "compiler", "gradients")


SERVER_STAGE = "staging/native-server"
COMPILER_STAGE = "staging/compiler-integrity"


def jobs_for(pr):
    if pr["base"]["ref"] == COMPILER_STAGE:
        return JOBS + ("generated-prefill",)
    return JOBS + ("native-server",) if pr["base"]["ref"] == SERVER_STAGE else JOBS


def eligible(pr, repo, owner):
    head = pr["head"]
    return (pr["user"]["login"] == owner and pr["base"]["ref"] in ("main", SERVER_STAGE, COMPILER_STAGE)
            and (head.get("repo") or {}).get("full_name") == repo
            and re.fullmatch(r"lab/[A-Za-z0-9._/-]+", head["ref"])
            and all(re.fullmatch("[a-f0-9]{40}", pr[k]["sha"]) for k in ("base", "head")))


def identity(pr, job, policy):
    payload = [pr["number"], pr["base"]["ref"], pr["base"]["sha"], pr["head"]["sha"], job, policy]
    if job == "boundary":
        payload.append(pr["body"])
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


def main():
    # The API client and pinned SSH transport live outside repository checkouts.
    from forge_client import call, F
    os.umask(0o077)
    repo = "antshiv/C-Kernel-Engine"
    prefix = "repos/" + repo
    config = F / "ops"
    policy = hashlib.sha256(b"".join((config / f).read_bytes() for f in
                            ("forge_preflight.sh", "run-review", "lab", "forge_checks.py"))).hexdigest()
    results = F / "checks"
    results.mkdir(exist_ok=True)
    for pr in call(prefix + "/pulls?state=open&limit=50"):
        if not eligible(pr, repo, "antshiv"):
            continue
        base, head = (pr[k]["sha"] for k in ("base", "head"))
        for job in jobs_for(pr):
            key = identity(pr, job, policy)
            done = results / (key + ".json")
            if done.exists():
                continue
            def report(state, description):
                call(prefix + "/statuses/" + head, dict(context="local/" + job, state=state,
                     description=description, target_url=pr["html_url"]))
            report("pending", "Ryzen preflight against " + base[:10])
            started = time.monotonic()
            worker_job = ("compiler-core" if job == "compiler" and
                          pr["base"]["ref"] == COMPILER_STAGE else job)
            proc = subprocess.run([config / "peer", f"{config}/run-review {base} {head} {worker_job} {key}"],
                                  input=(pr["body"] or "").encode(), stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=1650)
            (results / (key + ".log")).write_bytes(proc.stdout)
            if proc.returncode not in (0, 1):
                report("error", "Replica or worker unavailable. Automatic retry pending.")
                continue
            state = "success" if proc.returncode == 0 else "failure"
            duration = int(time.monotonic() - started)
            now = call(prefix + "/pulls/" + str(pr["number"]))
            if now["state"] != "open" or identity(now, job, policy) != key:
                break
            report(state, f"Ryzen {duration}s · base {base[:10]} · log {key[:12]}")
            done.write_text(json.dumps(dict(pr=pr["number"], base=base, head=head, job=job,
                                            state=state, seconds=duration, policy=policy)))
            print(pr["number"], head[:10], job, state, duration, key[:12], flush=True)


if __name__ == "__main__":
    main()
