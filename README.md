# File Sync Engine

I use rsync without really knowing how it avoids re-sending whole
files, so I built a small version of the idea to find out. Two parts:

1. **Delta engine** (`syncengine/chunking.py`, `delta.py`) - the rsync
   trick: split the old file into blocks, index them by a weak rolling
   checksum (Adler-style, with an O(1) roll when the window slides) plus
   a SHA-256 strong hash, then slide a window over the new file. Blocks
   that match become `copy` ops ("you already have these bytes at offset
   X"), everything else is `literal` bytes that actually need sending.
   `apply_delta` rebuilds the new file from old + delta, and the CLI
   verifies the reconstruction byte for byte.
2. **Directory sync** (`syncengine/planner.py`) - scan source and
   destination (size, mtime, SHA-256), produce a plan per file
   (copy / update / unchanged / conflict / delete), then execute it.
   `--dry-run` prints the plan and touches nothing. If the destination
   copy is newer than the source, that's a conflict and you pick the
   strategy: `skip` (default), `source-wins`, `newer-wins`, or
   `keep-both` (destination saved as `file.conflict` first). Deleting
   extra destination files only happens with explicit `--delete`.

## Run it

```bash
python3 -m syncengine delta old.txt new.txt --chunk 256
python3 -m syncengine sync ./src ./dst --dry-run
python3 -m syncengine sync ./src ./dst --strategy keep-both
python3 -m unittest discover -s tests -v
```

Standard library only, Python 3.10+.

## Sample output (actual run)

Appending one line to a 3200-byte log file:

```
$ python3 -m syncengine delta old.txt new.txt --chunk 256
old=3200B new=3217B chunk=256
ops=13 copied=3072B literal(to send)=145B
reconstruction check: OK
```

Only 145 of 3217 bytes would need to go over the wire. And a dry-run
directory sync:

```
$ python3 -m syncengine sync ./src ./dst --dry-run
[dry-run] update: log.txt 3 -> 18 bytes
[dry-run] copy: notes.txt 6 bytes, new
summary: copy=1, update=1
```

## Honest limitations

- Everything is loaded into memory; no streaming. Fine for learning,
  not for a 4 GB file.
- Fixed-size blocks only. rsync also handles the tail block and
  variable block sizes better; here a partial final block is always
  sent as literal.
- Conflict detection is just "destination mtime newer + content
  differs". A real sync tool keeps a state database of last-synced
  hashes to tell "both changed" from "one changed".
- The directory sync copies whole files; it doesn't yet use the delta
  engine for updates (that's the obvious next step).

## Layout

- `syncengine/chunking.py` - rolling checksum, roll identity, signatures
- `syncengine/delta.py` - delta computation, apply, stats
- `syncengine/planner.py` - scan, plan, execute with strategies
- `syncengine/cli.py` - `sync` and `delta` subcommands
- `tests/test_sync.py` - 12 unittest tests
- `REPORT.md` - dated build report
