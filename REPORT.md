# Report - File Sync Engine

Date: 2026-12-30

## Objective

Understand rsync-style sync by building it: chunking with a rolling
checksum, delta computation/reconstruction, and a directory sync
planner with conflict strategies and dry-run.

## How it works

`chunking.py` implements an Adler-style weak checksum and the roll
identity (`a' = a - out + in`, `b' = b - window*out + a' - 1`) so
sliding the window is O(1); block signatures pair the weak checksum
with SHA-256. `delta.py` indexes old blocks by weak checksum, slides a
window over the new data (rolling the checksum, confirming matches with
the strong hash), and emits merged `copy`/`literal` ops; `apply_delta`
rebuilds the file and validates copy ranges. `planner.py` scans both
trees (size/mtime/SHA-256), plans copy/update/unchanged/conflict/delete
per file, and executes with `skip` / `source-wins` / `newer-wins` /
`keep-both` conflict strategies; dry-run touches nothing and deletes
require an explicit flag.

## Tests actually run

`python3 -m unittest discover -s tests -v` on 2026-12-30: **12 tests,
all passed** (roll identity vs recompute over 200 slides, signature
block sizes, delta round-trips for identical/insertion/empty/different
files, bad copy op rejected, plan copy/update/unchanged, all conflict
strategies, keep-both preserves destination, dry-run touches nothing,
delete only when asked).

Sample runs: appending a line to a 3200-byte file gave a delta with
145 literal bytes / 3072 copied and reconstruction OK; dry-run sync
planned 1 copy + 1 update. Full output in README.md.

## Limitations

In-memory only, fixed block size, partial tail block always literal,
mtime-based conflict detection (no last-synced state DB), directory
sync copies whole files instead of using deltas yet.

## Next steps

1. Use the delta engine for file updates in directory sync.
2. Keep a `.syncstate.json` of last-synced hashes for real
   both-sides-changed conflict detection.
3. Streaming/chunked file reads for large files.
