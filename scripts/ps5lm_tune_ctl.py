#!/usr/bin/env python3
"""PS5LM tuning control: apply profiles, remote quit/launch, status and benchmark.

SPDX-License-Identifier: LicenseRef-MITNC-1.0
This file is licensed under MITNC-1.0 (MIT + NO CLAUDE, see LICENSE).

Requires: Python 3.9+, no third-party packages.
"""
import argparse
import hashlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from ftplib import FTP
from pathlib import Path

TIMEOUT = 30
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def log(*args):
    print(*args, flush=True)


def require_host(args):
    if not args.host:
        sys.exit("error: --host is required (or set PS5LM_HOST)")


def require_launch_auth(args):
    cookie = args.tachen_cookie
    if not cookie and args.cookie_jar:
        try:
            for line in Path(args.cookie_jar).read_text(encoding="utf-8", errors="replace").splitlines():
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 7 and parts[5] == "tachen":
                    cookie = parts[6]
        except OSError as exc:
            sys.exit(f"error: cannot read cookie jar: {exc}")
    if not cookie:
        sys.exit("error: TacHen cookie required (--tachen-cookie, --cookie-jar, or TACHEN_COOKIE)")
    if not args.tachen_csrf:
        sys.exit("error: TacHen CSRF token required (--tachen-csrf or TACHEN_CSRF)")
    return cookie, args.tachen_csrf


def base_http(args, port):
    return f"http://{args.host}:{port}"


def ftp_conn(args):
    ftp = FTP()
    ftp.connect(args.host, args.ftp_port, timeout=TIMEOUT)
    ftp.login()
    ftp.sock.settimeout(120)
    return ftp


def ftp_read(ftp, path):
    buf = io.BytesIO()
    ftp.retrbinary(f"RETR {path}", buf.write)
    return buf.getvalue()


def ftp_write(ftp, path, data):
    ftp.storbinary(f"STOR {path}", io.BytesIO(data))


def health(args):
    try:
        with OPENER.open(f"{base_http(args, args.llama_port)}/health", timeout=3) as r:
            return r.status
    except Exception:
        return 0


def api_state(args, cookie):
    req = urllib.request.Request(f"{base_http(args, args.api_port)}/api/state")
    req.add_header("Cookie", cookie)
    req.add_header("Referer", f"{base_http(args, args.api_port)}/")
    with OPENER.open(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def api_command(args, cookie, csrf, payload):
    base = base_http(args, args.api_port)
    req = urllib.request.Request(f"{base}/api/command", data=json.dumps(payload).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Origin", base)
    req.add_header("Referer", f"{base}/")
    req.add_header("X-TacHen-CSRF", csrf)
    req.add_header("Cookie", cookie)
    try:
        with OPENER.open(req, timeout=25) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:
        return 0, str(exc)


def backup_dir(args):
    path = Path(args.base_dir) / "backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cmd_apply(args):
    require_host(args)
    args_file = env_file = None
    if args.profile:
        profile_dir = Path(args.profile)
        if not profile_dir.is_dir():
            sys.exit(f"error: profile directory not found: {profile_dir}")
        candidate = profile_dir / "app-args.txt"
        if candidate.is_file():
            args_file = candidate
        candidate = profile_dir / "env.txt"
        if candidate.is_file():
            env_file = candidate
    if args.args:
        args_file = Path(args.args)
    if args.env:
        env_file = Path(args.env)
    if not args_file and not env_file:
        sys.exit("error: nothing to apply; use --profile, --args, or --env")

    for label, path in (("app-args", args_file), ("env", env_file)):
        if path and not path.is_file():
            sys.exit(f"error: {label} file not found: {path}")

    ftp = ftp_conn(args)
    ts = time.strftime("%Y%m%d-%H%M%S")
    for name, remote in (("app-args", "/data/PS5LM/app-args.txt"), ("env", "/data/PS5LM/env.txt")):
        try:
            old = ftp_read(ftp, remote)
            backup = backup_dir(args) / f"bak-{ts}-{name}.txt"
            backup.write_bytes(old)
            log(f"backup {name}: {len(old)} B -> {backup}")
        except Exception as exc:
            log(f"backup {name} failed: {exc}")

    uploads = []
    if args_file:
        uploads.append((args_file, "/data/PS5LM/app-args.txt", "app-args"))
    if env_file:
        uploads.append((env_file, "/data/PS5LM/env.txt", "env"))
    for local, remote, label in uploads:
        data = local.read_bytes()
        ftp_write(ftp, remote, data)
        back = ftp_read(ftp, remote)
        ok = hashlib.sha256(back).hexdigest() == hashlib.sha256(data).hexdigest()
        log(f"upload {label}: {len(data)} B sha256={hashlib.sha256(data).hexdigest()[:16]} verify={ok}")
        if not ok:
            ftp.quit()
            sys.exit(f"error: verify failed for {label}")
    ftp.quit()


def cmd_quit(args):
    require_host(args)
    ftp = ftp_conn(args)
    ftp_write(ftp, "/data/PS5LM/quit", b"q")
    ftp.quit()
    log("quit flag stored")
    for i in range(45):
        if health(args) == 0:
            log(f"8081 down after {i + 1}s")
            break
        time.sleep(1)
    else:
        log("WARN: 8081 still up after 45s")
    time.sleep(3)


def make_launcher(args, tag):
    launcher = Path(args.launcher) if args.launcher else Path(args.base_dir) / "launch99578f.elf"
    if not launcher.is_file():
        sys.exit(f"error: launcher ELF not found: {launcher} (use --launcher or PS5LM_LAUNCHER)")
    old = b"relaunch-778-r9"
    new = b"relaunch-778-" + tag.encode("ascii")
    if len(new) != len(old):
        sys.exit("error: launch tag must be exactly 2 ASCII characters")
    data = launcher.read_bytes()
    count = data.count(old)
    if count != 1:
        sys.exit(f"error: expected exactly one launcher marker, found {count}")
    return data.replace(old, new)


def cmd_launch(args):
    require_host(args)
    cookie, csrf = require_launch_auth(args)
    tag = args.tag
    if len(tag) != 2:
        sys.exit("error: tag must be exactly 2 ASCII characters")
    elf = make_launcher(args, tag)
    jid = hashlib.md5(elf + tag.encode("ascii")).hexdigest()
    name = f"launch99578{tag}.elf"
    meta = json.dumps({"id": jid, "name": name, "bytes": len(elf), "expectedSha256": None}).encode()
    ftp = ftp_conn(args)
    ftp_write(ftp, f"/data/tachen/inbox/{jid}.payload", elf)
    ftp_write(ftp, f"/data/tachen/inbox/{jid}.json", meta)
    log(f"inbox upload: id={jid} elf={len(elf)} sha={hashlib.sha256(elf).hexdigest()[:16]}")
    ftp.quit()

    seen = False
    for i in range(30):
        state = api_state(args, cookie)
        item = next((x for x in state.get("inbox", []) if x.get("id") == jid), None)
        if item and item.get("status") == "verified":
            seen = True
            log(f"inbox verified after {i + 1}s")
            break
        time.sleep(1)
    if not seen:
        log("WARN: new inbox entry not verified in 30s")

    payload = {
        "command": "job.enqueue",
        "args": {
            "kind": "payload.dispatch",
            "input": {"id": jid},
            "key": f"tune-{tag}-{int(time.time())}",
        },
    }
    code, body = api_command(args, cookie, csrf, payload)
    log("dispatch:", code, body[:300])
    try:
        job = json.loads(body)["result"]["id"]
    except Exception:
        job = None
    for i in range(45):
        state = api_state(args, cookie)
        if job:
            entry = next((x for x in state.get("jobs", []) if x.get("id") == job), None)
            if entry and entry.get("status") in ("completed", "failed", "interrupted"):
                log(f"job {entry.get('status')} err={entry.get('error')}")
                break
        time.sleep(1)
    for i in range(105):
        if health(args) == 200:
            log(f"8081 up after {i + 1}s")
            return
        time.sleep(1)
    log("WARN: 8081 not up after 105s")


def cmd_status(args):
    require_host(args)
    status = health(args)
    log(f"health={status}")
    try:
        with OPENER.open(f"{base_http(args, args.llama_port)}/v1/models", timeout=8) as r:
            body = r.read().decode("utf-8", "replace")
        log(f"models http={r.status}")
        try:
            data = json.loads(body)
            for item in data.get("data", []):
                log(f"  id={item.get('id')} n_ctx={item.get('meta', {}).get('n_ctx')}")
            if not data.get("data"):
                log(body[:1000])
        except json.JSONDecodeError:
            log(body[:1000])
    except Exception as exc:
        log(f"models request failed: {exc}")


def cmd_bench(args):
    require_host(args)
    req = Path(args.req).read_bytes()
    out_dir = Path(args.out_dir) if args.out_dir else Path(args.base_dir) / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    request = urllib.request.Request(
        f"{base_http(args, args.llama_port)}/v1/chat/completions", data=req, method="POST"
    )
    request.add_header("Content-Type", "application/json")
    with OPENER.open(request, timeout=240) as resp:
        body = resp.read()
        code = resp.status
    elapsed = time.time() - t0
    (out_dir / f"{args.out}.json").write_bytes(body)
    try:
        data = json.loads(body)
        usage = data.get("usage", {})
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        log(
            f"http={code} wall={elapsed:.2f}s prompt={usage.get('prompt_tokens')} "
            f"completion={usage.get('completion_tokens')} chars={len(content)}"
        )
    except Exception as exc:
        log("parse err", exc, body[:200])
    try:
        ftp = ftp_conn(args)
        llama_log = ftp_read(ftp, "/data/PS5LM/llama.log")
        ftp.quit()
        (out_dir / f"{args.out}.llama.log").write_bytes(llama_log)
        lines = llama_log.decode("utf-8", "replace").splitlines()
        for line in lines[-25:]:
            if any(k in line for k in ("print_timing", "eval time", "prompt eval", "draft acceptance", "graph reallocs")):
                log("LOG:", line.strip())
    except Exception as exc:
        log(f"llama.log fetch failed: {exc}")


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--host", default=os.environ.get("PS5LM_HOST"), help="PS5 IP/hostname (or PS5LM_HOST)")
    common.add_argument(
        "--base-dir",
        default=os.environ.get("PS5LM_KIT_DIR", str(Path.home() / ".ps5lm-kit")),
        help="local state/backup/results directory (or PS5LM_KIT_DIR)",
    )
    common.add_argument("--ftp-port", type=int, default=2121)
    common.add_argument("--api-port", type=int, default=8780)
    common.add_argument("--llama-port", type=int, default=8081)
    common.add_argument("--tachen-cookie", default=os.environ.get("TACHEN_COOKIE"))
    common.add_argument("--tachen-csrf", default=os.environ.get("TACHEN_CSRF"))
    common.add_argument("--cookie-jar", default=os.environ.get("TACHEN_COOKIE_JAR"))
    common.add_argument("--launcher", default=os.environ.get("PS5LM_LAUNCHER"), help="launcher ELF path (or PS5LM_LAUNCHER)")

    ap = argparse.ArgumentParser(description="PS5LM tuning control (MITNC-1.0: MIT + NO CLAUDE)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("apply", parents=[common], help="backup and upload app-args/env via FTP")
    p.add_argument("--profile", help="profile directory containing app-args.txt and/or env.txt")
    p.add_argument("--args", help="explicit app-args.txt path")
    p.add_argument("--env", help="explicit env.txt path")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("quit", parents=[common], help="write /data/PS5LM/quit and wait for 8081 to stop")
    p.set_defaults(func=cmd_quit)

    p = sub.add_parser("launch", parents=[common], help="launch via TacHen payload.dispatch")
    p.add_argument("tag", help="2-character launch tag; must be unique per boot")
    p.set_defaults(func=cmd_launch)

    p = sub.add_parser("status", parents=[common], help="print health and /v1/models")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("bench", parents=[common], help="post a chat completion request and collect llama.log")
    p.add_argument("req", help="request JSON file")
    p.add_argument("out", help="output prefix inside results directory")
    p.add_argument("--out-dir", help="override results directory")
    p.set_defaults(func=cmd_bench)
    return ap


def main():
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()