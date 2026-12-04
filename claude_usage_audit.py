#!/usr/bin/env python3
"""Claude Code usage audit.

Reads the session logs Claude Code keeps in ~/.claude/projects (*.jsonl),
removes duplicate API calls, and shows where your usage goes: by day, by
chat vs. scheduled task, by model, by session, and by scheduled task.

Each call gets an approximate cost weight so the numbers are comparable:
    input 1, cache write 1.25 (1-hour cache write 2), cache read 0.1, output 5
These are rough ratios based on public API pricing, not your actual bill.
They're meant to show which sessions eat the most, not to count dollars.

Usage:
    python3 claude_usage_audit.py day            # last 21 days, one row per day
    python3 claude_usage_audit.py kind --days 7  # chat vs. scheduled tasks, with or without subagents
    python3 claude_usage_audit.py model          # per day and model
    python3 claude_usage_audit.py sess --since 11-01   # top 30 sessions since Nov 1
    python3 claude_usage_audit.py sched          # scheduled tasks ranked by usage
    python3 claude_usage_audit.py ctx            # median context size at the start of each session

Everything stays on your machine. Nothing is written or sent anywhere.
"""
import argparse
import glob
import json
import os
import re
import time
from collections import defaultdict
from datetime import datetime

ROOT = os.path.expanduser("~/.claude/projects")
SCHED_TAG = re.compile(r'<scheduled-task name="([^"]+)"')


def weight(u):
    cc = u.get("cache_creation") or {}
    w1h = cc.get("ephemeral_1h_input_tokens", 0) or 0
    cw = u.get("cache_creation_input_tokens", 0) or 0
    w5 = max(cw - w1h, 0)
    return ((u.get("input_tokens", 0) or 0) + 1.25 * w5 + 2 * w1h
            + 0.1 * (u.get("cache_read_input_tokens", 0) or 0)
            + 5 * (u.get("output_tokens", 0) or 0))


def load(days, root):
    cut = time.time() - days * 86400
    recs = []        # (local time, session id, model, usage, is_subagent)
    sess_meta = {}   # session id -> "sched:<name>" or "chat:<first 60 chars of first prompt>"
    for path in glob.glob(root + "/**/*.jsonl", recursive=True):
        if os.path.getmtime(path) < cut:
            continue
        is_sub = "/subagents/" in path
        sid = path.split("/subagents/")[0].rsplit("/", 1)[-1] if is_sub else os.path.basename(path)[:-6]
        seen = set()
        try:
            f = open(path, errors="ignore")
        except OSError:
            continue
        with f:
            for line in f:
                if '"usage"' not in line and '"type":"user"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not is_sub and d.get("type") == "user" and sid not in sess_meta:
                    c = d.get("message", {}).get("content")
                    if isinstance(c, str):
                        txt = c
                    elif isinstance(c, list) and c and isinstance(c[0], dict):
                        txt = c[0].get("text", "")
                    else:
                        txt = ""
                    m = SCHED_TAG.search(txt or "")
                    sess_meta[sid] = ("sched:" + m.group(1)) if m else ("chat:" + (txt or "")[:60].replace("\n", " "))
                if d.get("type") != "assistant":
                    continue
                msg = d.get("message", {})
                u = msg.get("usage")
                if not u:
                    continue
                mid = msg.get("id") or d.get("requestId") or d.get("uuid")
                if mid in seen:
                    continue
                seen.add(mid)
                ts = d.get("timestamp")
                if not ts:
                    continue
                t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
                if t.timestamp() < cut:
                    continue
                recs.append((t, sid, msg.get("model", "?"), u, is_sub))
    return recs, sess_meta


def agg(recs, keyf):
    a = defaultdict(lambda: [0, 0, 0, 0, 0.0, 0])
    for t, sid, model, u, sub in recs:
        k = keyf(t, sid, model, sub)
        if k is None:
            continue
        x = a[k]
        x[0] += u.get("input_tokens", 0) or 0
        x[1] += u.get("cache_creation_input_tokens", 0) or 0
        x[2] += u.get("cache_read_input_tokens", 0) or 0
        x[3] += u.get("output_tokens", 0) or 0
        x[4] += weight(u)
        x[5] += 1
    return a


def M(n):
    return f"{n / 1e6:7.1f}M"


def main():
    p = argparse.ArgumentParser(description="See where your Claude Code usage goes.")
    p.add_argument("mode", nargs="?", default="day", choices=["day", "kind", "model", "sess", "sched", "ctx"])
    p.add_argument("--days", type=int, default=21, help="how many days back to read (default 21)")
    p.add_argument("--since", default="", help="for sess and sched: only count from this date on, MM-DD")
    p.add_argument("--root", default=ROOT, help="Claude Code projects folder (default ~/.claude/projects)")
    a = p.parse_args()

    recs, meta = load(a.days, a.root)
    if not recs:
        print(f"No usage found in {a.root} for the last {a.days} days.")
        return

    if a.mode == "day":
        r = agg(recs, lambda t, s, m, sub: t.strftime("%m-%d %a"))
        print("date        calls    input  cacheW   cacheR   output  weighted")
        for k in sorted(r):
            x = r[k]
            print(k, f"{x[5]:6d}", M(x[0]), M(x[1]), M(x[2]), M(x[3]), M(x[4]))

    elif a.mode == "kind":
        def kf(t, s, m, sub):
            k = "sched" if meta.get(s, "chat:?").startswith("sched") else "chat"
            return (t.strftime("%m-%d"), k + ("+sub" if sub else ""))
        r = agg(recs, kf)
        cols = ["chat", "chat+sub", "sched", "sched+sub"]
        print("date   ", "  ".join(f"{c:>10}" for c in cols))
        for dd in sorted({k[0] for k in r}):
            print(dd, "  ".join(f"{r[(dd, c)][4] / 1e6:9.1f}M" for c in cols))

    elif a.mode == "model":
        r = agg(recs, lambda t, s, m, sub: (t.strftime("%m-%d"), m))
        print("date   model                        weighted  calls")
        for k in sorted(r):
            print(k[0], f"{k[1]:<28}", M(r[k][4]), f"{r[k][5]:6d}")

    elif a.mode == "sess":
        r = agg(recs, lambda t, s, m, sub: s if t.strftime("%m-%d") >= a.since else None)
        tot = sum(x[4] for x in r.values()) or 1
        print("total weighted", M(tot))
        print("weighted  share  calls  session   first prompt / scheduled task")
        for k, x in sorted(r.items(), key=lambda kv: -kv[1][4])[:30]:
            print(M(x[4]), f"{100 * x[4] / tot:5.1f}%", f"{x[5]:5d}", k[:8], meta.get(k, "?")[:70])

    elif a.mode == "sched":
        def sf(t, s, m, sub):
            kind = meta.get(s, "")
            if kind.startswith("sched") and t.strftime("%m-%d") >= a.since:
                return kind.split(":", 1)[1]
            return None
        r = agg(recs, sf)
        if not r:
            print("No scheduled-task sessions found.")
            return
        print("scheduled total", M(sum(x[4] for x in r.values())))
        for k, x in sorted(r.items(), key=lambda kv: -kv[1][4]):
            print(M(x[4]), f"{x[5]:5d}", k)

    elif a.mode == "ctx":
        # Context size on the first call of each session (cache read + write + input).
        # A rising median means every new session starts heavier, e.g. a growing CLAUDE.md.
        first = {}
        for t, sid, model, u, sub in sorted(recs, key=lambda r: r[0]):
            if sub or sid in first:
                continue
            first[sid] = (t, (u.get("input_tokens", 0) or 0)
                          + (u.get("cache_creation_input_tokens", 0) or 0)
                          + (u.get("cache_read_input_tokens", 0) or 0))
        byd = defaultdict(list)
        for t, n in first.values():
            byd[t.strftime("%m-%d")].append(n)
        print("date   sessions  median starting context (tokens)")
        for dd in sorted(byd):
            v = sorted(byd[dd])
            print(dd, f"{len(v):8d}", f"{v[len(v) // 2]:>10,}")


if __name__ == "__main__":
    main()
