#!/usr/bin/env python3
"""Deterministic, fail-closed one-item agent triage; Python stdlib only.

Usage from clone: python3 scripts/agent-pass-triage.py start --repo-root "$PWD" --run-id "$RUN_ID"
Use the *same* command on EN_COURS; do not poll or kill it via an agent tool.
All cache and logs live under git-dir, never in the working tree.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import shlex
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

# Single authority for per-repository commands, priorities, and agent-readable sources.
PROJECTS: dict[str, dict[str, Any]] = {
    "nabla-compose": {
        "gate": (("uv", "sync", "--frozen"), ("just", "offline")),
        "roadmaps": ("docs/roadmap-portfolio.md", "docs/roadmap.md"),
        "priorities": ("H17", "H05", "H13", "H10", "H04", "H19", "H18"),
    },
    "fastapi-sample": {
        "gate": (("uv", "sync", "--frozen"), ("just", "test-local-first")),
        "roadmaps": ("docs/engineering-roadmap.md",),
        "priorities": ("P0", "P1"),
    },
    "nabla-hooks": {
        "gate": (("uv", "sync", "--frozen"), ("uv", "run", "--frozen", "pytest", "-q", "tests")),
        "roadmaps": ("docs/roadmap.md",),
        "priorities": ("H01", "H02", "H03", "H04"),
    },
}
SOURCES = {
    "AGENTS.md": "all / mandatory",
    "CLAUDE.md": "Claude / adapter",
    ".claude/CLAUDE.md": "Claude / conditional",
    "agent.md": "OpenCode build / adapter",
    ".opencode/agents/build.md": "OpenCode build / gpt-4.1-mini",
    ".opencode/agents/reviewer.md": "OpenCode reviewer / conditional",
    "docs/agent-execution-playbook.md": "all / conditional",
    ".agents/skills/nabla-roadmap-loop/SKILL.md": "all / roadmap only",
    ".agents/skills/local-first-quality/SKILL.md": "all / CI only",
    "docs/agent-pass-rule-audit.md": "all / audit only",
    "docs/agent-pass-job.message.md": "gpt-4.1 / codex / Claude; scheduler installation conditional",
}
RED = {"failure", "timed_out", "startup_failure", "cancelled", "action_required"}
WAIT = min(110.0, max(0.0, float(os.getenv("AGENT_PASS_WAIT", "110"))))
TIMEOUT = max(1.0, float(os.getenv("AGENT_PASS_GATE_TIMEOUT", "900")))


def command(argv: list[str], cwd: Path, timeout: float = 25) -> tuple[int, str]:
    try:
        p = subprocess.run(
            argv,
            cwd=cwd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
        # Sortie complète : tronquer la tête casse le JSON de `gh pr list` (> 8 000 caractères).
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 124 if isinstance(exc, subprocess.TimeoutExpired) else 127, str(exc)


def git(root: Path, *args: str) -> str:
    rc, out = command(["git", *args], root)
    if rc:
        raise RuntimeError(f"git {' '.join(args)}: exit {rc}")
    return out.strip()


def gh(root: Path, *args: str) -> list[dict] | None:
    rc, out = command(["gh", *args], root)
    if rc:
        return None
    try:
        value = json.loads(out)
        return value if isinstance(value, list) else None
    except json.JSONDecodeError:
        return None


def atomic(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as fp:
        os.fchmod(fp.fileno(), 0o600)
        json.dump(data, fp, ensure_ascii=False)
    os.replace(tmp, path)


def read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def metadata(root: Path) -> tuple[str, str, Path, str]:
    if not (root / "AGENTS.md").is_file():
        raise RuntimeError("AGENTS.md absent : dépôt non autorisé")
    repo = root.name
    if repo not in PROJECTS:
        raise RuntimeError(f"dépôt inconnu : {repo}")
    branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    sha = git(root, "rev-parse", "HEAD")
    gitdir_text = git(root, "rev-parse", "--absolute-git-dir")
    gitdir = Path(gitdir_text)
    return repo, branch, gitdir / "agent-pass" / sha, sha


def dirty(root: Path) -> bool:
    return bool(git(root, "status", "--porcelain", "--untracked-files=normal"))


def gate_env() -> dict[str, str]:
    # A non-interactive agent/cron shell has not activated mise, so its shims dir
    # is off PATH and a bare `just` raises FileNotFoundError (a false GATE_FAIL on
    # a clean HEAD). Append the shims dir as a fallback, never shadowing a tool
    # already on PATH, so interactive and CI runs keep their own resolution.
    env = dict(os.environ)
    shims = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "mise" / "shims"
    if shims.is_dir():
        env["PATH"] = f"{env.get('PATH', '')}{os.pathsep}{shims}"
    return env


def gate_worker(root: Path, state: Path, repo: str, sha: str) -> None:
    logpath = state / "gate.log"
    result: dict[str, Any] = {"sha": sha, "status": "NOT_RUN", "steps": [], "summary": ""}
    try:
        with logpath.open("w", encoding="utf-8") as log:
            os.fchmod(log.fileno(), 0o600)
            if git(root, "rev-parse", "HEAD") != sha or dirty(root):
                result["summary"] = "HEAD ou arbre modifié pendant le gate"
            else:
                for argv in PROJECTS[repo]["gate"]:
                    log.write("COMMAND " + " ".join(argv) + "\n")
                    log.flush()
                    try:
                        cp = subprocess.run(
                            argv,
                            cwd=root,
                            env=gate_env(),
                            stdout=log,
                            stderr=subprocess.STDOUT,
                            timeout=TIMEOUT,
                            check=False,
                        )
                        rc = cp.returncode
                    except (OSError, subprocess.TimeoutExpired) as exc:
                        rc = 124 if isinstance(exc, subprocess.TimeoutExpired) else 127
                        log.write(f"ERROR {type(exc).__name__}\n")
                    result["steps"].append({"argv": list(argv), "exit": rc})
                    if rc:
                        result["status"] = "FAIL" if rc != 124 else "NOT_RUN"
                        result["summary"] = f"{' '.join(argv)} : exit={rc}"
                        break
                else:
                    if git(root, "rev-parse", "HEAD") == sha and not dirty(root):
                        result["status"] = "PASS"
                        result["summary"] = "offline gate completed on clean committed HEAD"
                    else:
                        result["summary"] = "HEAD ou arbre modifié pendant le gate"
                # A non-executing test set can never constitute a PASS.
                log.flush()
                if result["status"] == "PASS" and "files=0" in logpath.read_text(encoding="utf-8"):
                    result["status"] = "NOT_RUN"
                    result["summary"] = "offline command did not exercise any files"
    except Exception as exc:  # Fail closed; do not leak raw tool errors.
        result["status"] = "NOT_RUN"
        result["summary"] = type(exc).__name__
    atomic(state / "result.json", result)


def resume(root: Path, state: Path, repo: str, sha: str) -> dict | None:
    state.mkdir(parents=True, mode=0o700, exist_ok=True)
    lockfile = state / "lock"
    with lockfile.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = read(state / "result.json")
        if result.get("sha") == sha:
            return result
        info = read(state / "worker.json")
        pid = info.get("pid", 0)
        live = False
        if isinstance(pid, int) and pid > 0:
            try:
                os.kill(pid, 0)
                status = Path(f"/proc/{pid}/stat")
                live = not (status.is_file() and status.read_text().split()[2] == "Z")
            except OSError:
                # Process is gone or inaccessible; treat as not live and allow restart.
                live = False
        if not live:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "_worker",
                    "--repo-root",
                    str(root),
                    "--sha",
                    sha,
                ],
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            atomic(state / "worker.json", {"pid": proc.pid, "sha": sha})
    until = time.monotonic() + WAIT
    while time.monotonic() < until:
        result = read(state / "result.json")
        if result.get("sha") == sha:
            return result
        time.sleep(min(0.15, max(0.0, until - time.monotonic())))
    return None


def pr_status(p: dict) -> str:
    if p.get("mergeable") in ("CONFLICTING", False):
        return "CONFLICT"
    for x in p.get("statusCheckRollup") or []:
        if str(x.get("conclusion") or x.get("state") or "").lower() in RED:
            return "RED"
    if p.get("mergeStateStatus") == "BEHIND":
        return "BEHIND"
    return "OK"


def observe(root: Path) -> tuple[list[dict] | None, list[dict] | None]:
    prs = gh(
        root,
        "pr",
        "list",
        "--state",
        "open",
        "--limit",
        "50",
        "--json",
        "number,title,headRefName,baseRefName,mergeable,mergeStateStatus,statusCheckRollup,isDraft,url",
    )
    runs = gh(
        root,
        "run",
        "list",
        "--branch",
        "master",
        "--limit",
        "30",
        "--json",
        "workflowName,conclusion,databaseId,headSha",
    )
    return prs, runs


def select(
    root: Path,
    state: Path,
    repo: str,
    branch: str,
    gate: dict,
    prs: list[dict] | None,
    runs: list[dict] | None,
) -> tuple[str, str]:
    """Exactly one action: fail-closed gate, open PR, red master, roadmap."""
    if gate["status"] != "PASS":
        return "GATE_" + gate["status"], f"tail -n 80 {shlex.quote(str(state / 'gate.log'))}"
    if prs is None or runs is None:
        return "OBSERVATION_INCOMPLETE", "gh auth status"
    ours = [p for p in prs if p.get("headRefName") == branch]
    ordered = ours + [p for p in prs if p not in ours]
    for s in ("CONFLICT", "RED", "BEHIND"):
        for p in ordered:
            if pr_status(p) == s:
                n = p.get("number")
                return f"PR_{s}_#{n}", f"gh pr view {int(n or 0)} --json mergeable,headRefName,baseRefName,statusCheckRollup"
    latest: dict[str, dict] = {}
    for r in runs:
        latest.setdefault(r.get("workflowName", "?"), r)
    for r in latest.values():
        if r.get("conclusion") in RED:
            return "MASTER_CI_RED", f"gh run view {int(r.get('databaseId') or 0)} --log-failed"
    # An already open roadmap/agent PR is the continuation target, never a new micro-PR.
    candidates = [p for p in prs if p.get("headRefName") != branch and any(token in str(p.get("title", "")).lower() for token in ("roadmap", "agent pass", "agent instruction"))]
    if candidates:
        p = candidates[0]
        name = p.get("headRefName", "")
        if name.startswith(("openclaw/", "feat/", "fix/", "docs/")):
            return f"REUSE_PR_#{p.get('number')}", f"git fetch origin {shlex.quote(name)} && git switch {shlex.quote(name)}"
    roadmap = root / PROJECTS[repo]["roadmaps"][0]
    if not roadmap.is_file():
        return "SOURCE_MISSING", "git status --short"
    lines = roadmap.read_text(encoding="utf-8", errors="replace").splitlines()
    for item in PROJECTS[repo]["priorities"]:
        matches = [line for line in lines if line.startswith(f"| {item} |")]  # canonical table
        if matches and not any("| ACCEPTED |" in line for line in matches):
            return f"ROADMAP_{item}", f"grep -nF {shlex.quote('| ' + item + ' |')} {shlex.quote(str(roadmap))}"
    return "ROADMAP_REVIEW", f"sed -n '1,60p' {shlex.quote(str(roadmap))}"


def report(
    root: Path,
    state: Path,
    repo: str,
    branch: str,
    sha: str,
    run_id: str,
) -> str:
    result = read(state / "result.json")
    started = read(state / ("run-" + safe_id(run_id) + ".json")) if run_id else {}
    prs, runs = observe(root)
    incomplete = prs is None or runs is None
    latest: dict[str, dict] = {}
    for r in runs or []:
        latest.setdefault(r.get("workflowName", "?"), r)
    red_ci = any(x.get("conclusion") in RED for x in latest.values())
    ci_verified = bool(latest) and all(x.get("conclusion") == "success" for x in latest.values())
    bad_pr = bool(prs and any(pr_status(x) != "OK" for x in prs))
    ours = [p for p in (prs or []) if p.get("headRefName") == branch]
    pr_verified = bool(ours) and any(any(x.get("conclusion") == "SUCCESS" for x in (p.get("statusCheckRollup") or [])) for p in ours)
    branch_ok = branch not in {"master", "main"}
    clean = not dirty(root)
    same_sha = result.get("sha") == sha
    rc, changed = command(["git", "diff", "--name-only", "origin/master...HEAD"], root)
    code_changed = rc == 0 and any(p and not p.startswith(("docs/", ".github/")) and not p.endswith(".md") for p in changed.splitlines())
    success = branch_ok and clean and same_sha and result.get("status") == "PASS" and not incomplete and ci_verified and pr_verified and not red_ci and not bad_pr and code_changed
    # Silence is impossible without start and report in the same explicitly bound run.
    silence = (
        bool(run_id)
        and started.get("sha") == sha
        and not incomplete
        and not bad_pr
        and ci_verified
        and not red_ci
        and not code_changed
        and not prs
        and same_sha
        and result.get("status") == "PASS"
        and clean
        and branch_ok
    )
    icon = "✅" if success else "⚠️" if same_sha else "AUTOMATION_FAILED"
    label = "permis" if silence else "interdit"
    gate_status = result.get("status", "NOT_RUN") if same_sha else "NOT_RUN"
    return (
        f"ICONE : {icon}\nNO_REPLY : {label}\n"
        f"SHA : {sha}\nBranche : {branch}\nPorte : {gate_status} ({result.get('summary', 'non exécutée')})\n"
        f"CI master : {'INCONNU' if not ci_verified and not red_ci else 'ROUGE' if red_ci else 'VERT (derniers workflows)'}\n"
        f"PR : {'INCONNU' if prs is None else 'rouge/conflit' if bad_pr else f'{len(prs)} ouvertes'}\n"
        f"CODED : {'oui' if code_changed else 'non'} ; TESTED : {'oui' if gate_status == 'PASS' else 'NOT_RUN'}\n"
        "DEPLOYED : NOT_RUN ; ACCEPTED : NOT_RUN\n"
        "Compte rendu : <modifications effectives>, <test et SHA>, <blocage ou prochaine action>."
    )


def safe_id(x: str) -> str:
    return "".join(c for c in x if c.isalnum() or c in "-_")[:72]


def inventory(root: Path) -> str:
    tracked = git(root, "ls-files").splitlines()
    paths = sorted(
        set(SOURCES)
        | {
            p
            for p in tracked
            if p.endswith("/SKILL.md")
            or "/prompts/" in p
            or "template" in p.lower()
            or p.endswith(".message.md")
            or "/prompts/" in p.lower()
            or p.startswith(
                (
                    ".claude/rules/",
                    ".opencode/commands/",
                    ".github/PULL_REQUEST_TEMPLATE",
                    ".github/ISSUE_TEMPLATE",
                ),
            )
        },
    )
    lines = ["fichier | octets UTF-8 | exécutant / chargement", "--- | ---: | ---"]
    for name in paths:
        p = root / name
        if not p.is_file():
            continue
        family = SOURCES.get(name, "all / conditional; discover exact caller")
        if name.startswith(".claude/rules/"):
            family = "Claude / conditional rules"
        elif name.startswith(".opencode/commands/"):
            family = "OpenCode build / conditional command"
        lines.append(f"{name} | {p.stat().st_size} | {family}")
    lines.append("external:nabla-openclaw/policies/cron/roadmap-pass.message.md | NOT_RUN | scheduler OpenClaw (distinct repo)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "check", "report", "inventory", "_worker"))
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--sha", default="")
    parser.add_argument("--run-id", default="")
    a = parser.parse_args(argv)
    root = a.repo_root.resolve()
    try:
        repo, branch, state, sha = metadata(root)
        if a.action == "inventory":
            print(inventory(root))
            return 0
        if a.action == "_worker":
            if a.sha != sha:
                return 3
            state.mkdir(parents=True, mode=0o700, exist_ok=True)
            gate_worker(root, state, repo, sha)
            return 0
        if branch in {"master", "main"}:
            print("ITEM : PROTECTED_BRANCH\nCOMMAND : git switch -c feat/agent-triage-$(date +%Y%m%d)\nNO_REPLY : interdit")
            return 2
        if dirty(root):
            print("ITEM : ARBRE_NON_COMMITÉ\nCOMMAND : git status --short; review and commit; rerun same action\nNO_REPLY : interdit")
            return 2
        if a.action == "report":
            print(report(root, state, repo, branch, sha, a.run_id))
            return 0
        if a.run_id and a.action == "start":
            state.mkdir(parents=True, mode=0o700, exist_ok=True)
            atomic(state / ("run-" + safe_id(a.run_id) + ".json"), {"sha": sha})
        gate = resume(root, state, repo, sha)
        if gate is None:
            print("EN_COURS : relance exactement la même commande (yieldMs: 120000)")
            return 0
        prs, runs = observe(root)
        item, action = select(root, state, repo, branch, gate, prs, runs)
        cmd = f"python3 {root / 'scripts/agent-pass-triage.py'} check --repo-root {root}"
        print(
            f"SHA : {sha}\nBranche : {branch}\nPorte : {gate['status']}\n"
            f"ITEM : {item}\nCOMMAND : cd {shlex.quote(str(root))} && {action}\nFOLLOW_UP : {cmd}\n"
            f"SOURCES : {', '.join(PROJECTS[repo]['roadmaps'])}",
        )
        return 0
    except RuntimeError as exc:
        print(f"AUTOMATION_FAILED : {exc}\nNO_REPLY : interdit", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
