"""Send work into a Codex Desktop session (or start one) via `codex app-server` and wait for the turn to finish.

find:  python -I -X utf8 codex_session.py find <name or keyword>
send:  python -I -X utf8 codex_session.py send --thread <id | 会话名 | 项目/会话名> --prompt-file <handoff.md / review-N.md>
start: python -I -X utf8 codex_session.py start --cwd <dir> --name <slug> --prompt-file <handoff.md>
Exit code 0 only when the turn completed. Sessions created by `start` show in Desktop only after it restarts.
"""
import argparse
import glob
import json
import os
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time

STATE_DB = os.path.expanduser("~/.codex/state_5.sqlite")
SANDBOX_TYPES = {"read-only": "readOnly", "workspace-write": "workspaceWrite", "danger-full-access": "dangerFullAccess"}
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def project_roots(db):
    roots = db.execute("select p.name, r.path from projects p join project_roots r on r.project_id = p.id").fetchall()
    return [(name, os.path.normcase(os.path.normpath(path))) for name, path in roots]


def project_of(cwd, roots):
    cwd = os.path.normcase(os.path.normpath(cwd))
    for name, root in roots:
        if cwd == root or cwd.startswith(root + os.sep):
            return name
    worktrees = os.path.normcase(os.path.expanduser("~/.codex/worktrees")) + os.sep
    if cwd.startswith(worktrees):
        for name, root in roots:
            if os.path.basename(cwd) == os.path.basename(root):
                return name
    return ""


def query_threads(where, args):
    db = sqlite3.connect(f"file:{STATE_DB}?mode=ro", uri=True)
    roots = project_roots(db)
    rows = db.execute(
        "select id, coalesce(name, ''), cwd, coalesce(git_branch, ''), source, updated_at_ms from threads "
        f"where archived = 0 and source in ('vscode', 'cli') and {where} order by updated_at_ms desc limit 50",
        args).fetchall()
    out = []
    for r in rows:
        cwd = (r[2] or "").replace("\\\\?\\", "")
        out.append({"project": project_of(cwd, roots), "name": r[1], "id": r[0], "cwd": cwd, "branch": r[3],
                    "updated": time.strftime("%Y-%m-%d %H:%M", time.localtime((r[5] or 0) / 1000))})
    return out


def repo_root():
    """Repo whose Codex Desktop project holds the implementation sessions.

    Override with CODEX_SESSION_REPO_ROOT (or run from inside the repo: git toplevel is used).
    """
    explicit = os.environ.get("CODEX_SESSION_REPO_ROOT")
    if explicit:
        return os.path.abspath(explicit)
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=os.getcwd(),
                             capture_output=True, text=True, check=True)
        return os.path.abspath(out.stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        sys.exit("cannot detect repo root; set CODEX_SESSION_REPO_ROOT or run from inside the repo")


def home_project():
    """Codex Desktop project whose root is this repo (the one Claude works in)."""
    root = repo_root()
    db = sqlite3.connect(f"file:{STATE_DB}?mode=ro", uri=True)
    name = project_of(root, project_roots(db))
    if not name:
        sys.exit(f"no Codex Desktop project has root {root}")
    return name


def resolve_thread(ref):
    """Accept a session id, `项目/会话名`, or a bare name (looked up in this repo's project only)."""
    if UUID.match(ref):
        return ref
    project, _, name = ref.rpartition("/")
    project = project or home_project()
    rows = [t for t in query_threads("name = ?", (name,)) if t["project"] == project]
    if len(rows) == 1:
        return rows[0]["id"]
    if not rows:
        sys.exit(f"no active Desktop session matching {ref!r}; use `find` to search")
    print(json.dumps(rows, ensure_ascii=False, indent=1), file=sys.stderr)
    sys.exit(f"{len(rows)} sessions match {ref!r}; use 项目/会话名 or the id")


def queue_via_desktop(tid, prompt, timeout):
    """Thread is held by Desktop: queue the message there and wait for a new task_complete in its rollout."""
    paths = glob.glob(os.path.expanduser(f"~/.codex/sessions/**/rollout-*-{tid}.jsonl"), recursive=True)
    if not paths:
        raise RuntimeError(f"rollout for {tid} not found")
    path = paths[0]

    def completions():
        out = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                if '"task_complete"' in line:
                    try:
                        out.append(json.loads(line)["payload"])
                    except (ValueError, KeyError):
                        pass
        return out

    before = len(completions())
    subprocess.run([shutil.which("codex"), "queue", "--thread", tid, "--message", prompt],
                   check=True, stdout=subprocess.DEVNULL)
    print("thread", tid, "(queued via Desktop)", flush=True)
    end = time.time() + timeout
    while time.time() < end:
        done = completions()
        if len(done) > before:
            last = done[-1]
            return {"thread": tid, "turn": last.get("turn_id") or last.get("root_turn_id"), "status": "completed",
                    "last_message": (last.get("last_agent_message") or "")[:500],
                    "at": time.strftime("%Y-%m-%d %H:%M:%S"), "via": "queue"}
        time.sleep(5)
    raise TimeoutError("timed out waiting for Desktop to finish the queued turn")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--cwd", required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--sandbox", default="danger-full-access",
                   choices=["read-only", "workspace-write", "danger-full-access"])
    s.add_argument("--writable-root", action="append", default=[])
    s.add_argument("--prompt-file", required=True)
    c = sub.add_parser("send")
    c.add_argument("--thread", required=True)
    c.add_argument("--prompt-file", required=True)
    c.add_argument("--sandbox", default="danger-full-access", choices=[*SANDBOX_TYPES, ""],
                   help="override the session's sandbox for this and later turns (\"\" keeps it); "
                        "ignored when Desktop holds the session and the message goes through codex queue")
    f = sub.add_parser("find")
    f.add_argument("keyword")
    f.add_argument("--all", action="store_true", help="search every Desktop project, not just this repo's")
    for p in (s, c):
        p.add_argument("--timeout", type=int, default=4 * 3600)
        p.add_argument("--log", help="append a one-line JSON result here")
    a = ap.parse_args()

    if a.cmd == "find":
        rows = query_threads("name like ?", (f"%{a.keyword}%",))
        if not a.all:
            here = home_project()
            rows = [t for t in rows if t["project"] == here]
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return
    if a.cmd == "send":
        a.thread = resolve_thread(a.thread)

    prompt = open(a.prompt_file, encoding="utf-8").read()
    proc = subprocess.Popen([shutil.which("codex"), "app-server"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    inbox = queue.Queue()
    threading.Thread(target=lambda: [inbox.put(l) for l in proc.stdout], daemon=True).start()
    counter = [0]

    def write(msg):
        proc.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        proc.stdin.flush()

    def wait(pred, timeout=120):
        end = time.time() + timeout
        while time.time() < end:
            try:
                m = json.loads(inbox.get(timeout=1).decode("utf-8"))
            except (queue.Empty, ValueError):
                continue
            if "id" in m and "method" in m:
                write({"jsonrpc": "2.0", "id": m["id"], "result": {"decision": "decline"}})
                print("declined server request:", m["method"], file=sys.stderr)
                continue
            if pred(m):
                return m
        raise TimeoutError("timed out waiting for app-server")

    def call(method, params):
        counter[0] += 1
        i = counter[0]
        write({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
        r = wait(lambda m: m.get("id") == i)
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        return r.get("result")

    try:
        call("initialize", {"clientInfo": {"name": "claude-planner", "version": "1"}})
        write({"jsonrpc": "2.0", "method": "initialized"})
        if a.cmd == "start":
            params = {"cwd": a.cwd, "sandbox": a.sandbox, "approvalPolicy": "never", "threadSource": "user"}
            if a.writable_root:
                params["config"] = {"sandbox_workspace_write": {"writable_roots": a.writable_root}}
            tid = call("thread/start", params)["thread"]["id"]
            call("thread/name/set", {"threadId": tid, "name": a.name})
        else:
            tid = a.thread
            try:
                call("thread/resume", {"threadId": tid})
            except RuntimeError as e:
                if "active writer" not in str(e):
                    raise
                result = queue_via_desktop(tid, prompt, a.timeout)
                tid = None
        if tid:
            print("thread", tid, flush=True)
            turn = {"threadId": tid, "input": [{"type": "text", "text": prompt}]}
            if a.cmd == "send" and a.sandbox:
                turn["approvalPolicy"] = "never"
                turn["sandboxPolicy"] = {"type": SANDBOX_TYPES[a.sandbox]}
            call("turn/start", turn)
            done = wait(lambda m: m.get("method") == "turn/completed"
                        and m.get("params", {}).get("threadId") == tid, timeout=a.timeout)
            turn = done["params"]["turn"]
            msgs = [i.get("text", "") for i in turn.get("items", []) if i.get("type") == "agentMessage"]
            result = {"thread": tid, "turn": turn.get("id"), "status": turn.get("status"),
                      "last_message": (msgs[-1] if msgs else "")[:500], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    finally:
        proc.stdin.close()
        proc.terminate()

    line = json.dumps(result, ensure_ascii=False)
    print(line)
    if a.log:
        with open(a.log, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    sys.exit(0 if result["status"] == "completed" else 1)


if __name__ == "__main__":
    main()
