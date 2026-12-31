"""CLI.

  python3 -m syncengine sync SRC DST [--dry-run] [--strategy skip|source-wins|newer-wins|keep-both] [--delete]
  python3 -m syncengine delta OLD NEW [--chunk 1024]
"""
from __future__ import annotations

import argparse
import sys

from .delta import apply_delta, compute_delta, delta_stats
from .planner import STRATEGIES, execute_plan, plan_sync


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="rsync-style sync engine (learning project)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("sync")
    sp.add_argument("src"); sp.add_argument("dst")
    sp.add_argument("--dry-run", action="store_true")
    sp.add_argument("--strategy", choices=STRATEGIES, default="skip")
    sp.add_argument("--delete", action="store_true", help="delete dst files missing from src")
    dp = sub.add_parser("delta")
    dp.add_argument("old"); dp.add_argument("new")
    dp.add_argument("--chunk", type=int, default=1024)
    args = p.parse_args(argv)

    try:
        if args.cmd == "sync":
            entries = plan_sync(args.src, args.dst, args.strategy, args.delete)
            for line in execute_plan(args.src, args.dst, entries, dry_run=args.dry_run):
                print(line)
            counts: dict[str, int] = {}
            for e in entries:
                counts[e.action] = counts.get(e.action, 0) + 1
            print("summary:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "nothing")
        else:
            with open(args.old, "rb") as fh:
                old = fh.read()
            with open(args.new, "rb") as fh:
                new = fh.read()
            ops = compute_delta(old, new, args.chunk)
            stats = delta_stats(ops, len(new))
            ok = apply_delta(old, ops) == new
            print(f"old={len(old)}B new={len(new)}B chunk={args.chunk}")
            print(f"ops={stats['ops']} copied={stats['copied_bytes']}B "
                  f"literal(to send)={stats['literal_bytes']}B")
            print(f"reconstruction check: {'OK' if ok else 'FAILED'}")
            return 0 if ok else 1
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
