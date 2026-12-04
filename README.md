# claude-code-usage-audit

See where your Claude Code usage goes.

One Python file, no dependencies. It reads the session logs Claude Code already keeps on your computer (`~/.claude/projects/**/*.jsonl`) and breaks your usage down by day, by chat vs. scheduled task, by model, by session, and by scheduled task. Nothing is sent anywhere and nothing is written to disk.

## Why

I can't write code, but I run Claude Code every day, with dozens of scheduled tasks, and I wanted to know why my weekly usage was going so fast. When I ran this on my own logs, more than half of my usage was going to sessions that had dragged on too long. Once I could see that, I knew what to change: start a new session at each natural break, and trim the files every session loads at the start.

## Usage

```bash
python3 claude_usage_audit.py day              # last 21 days, one row per day
python3 claude_usage_audit.py kind --days 7    # chat vs. scheduled tasks, with or without subagents
python3 claude_usage_audit.py model            # per day and model
python3 claude_usage_audit.py sess --since 11-01   # your 30 heaviest sessions since Nov 1
python3 claude_usage_audit.py sched            # scheduled tasks ranked by usage
python3 claude_usage_audit.py ctx              # median context size when each session starts
```

Options: `--days N` (how far back, default 21), `--since MM-DD` (for `sess` and `sched`), `--root PATH` (if your logs live somewhere else).

Example output of `sched`:

```
scheduled total    42.0M
   15.2M   310 weekly-report
    9.8M   205 daily-summary
    4.1M    96 inbox-cleanup
```

## How the numbers work

Claude Code logs every API call with its token counts. The script removes duplicate entries for the same call, then gives each call an approximate weight so different token types can be added up:

| token type | weight |
|---|---|
| input | 1 |
| cache write (5-minute) | 1.25 |
| cache write (1-hour) | 2 |
| cache read | 0.1 |
| output | 5 |

These ratios follow public API pricing. They aren't your bill and they aren't how subscription limits are counted exactly. Use them to compare sessions with each other, which is usually all you need to find the one eating everything.

Scheduled tasks are recognized by the `<scheduled-task name="...">` tag the Claude Code desktop app puts at the start of a scheduled session. Everything else counts as chat. Subagent logs (`/subagents/`) are counted under the session that started them.

## Things I learned from it

- Long sessions are expensive in a way that's easy to miss. Every new message re-reads the whole conversation from cache, so a session at 250k tokens of context costs far more per step than a fresh one.
- `ctx` shows how heavy every session is before you type anything. If that number keeps rising, something you load at startup (a long CLAUDE.md, a big memory index) keeps growing.
- `sched` is a quick way to find a scheduled task that quietly got too big.

## Requirements

Python 3.8 or newer. Works on macOS and Linux. Times are shown in your computer's local time zone.

## License

MIT
