import os
import tempfile
import time
import unittest

from syncengine.chunking import roll, rolling_checksum, signature
from syncengine.delta import apply_delta, compute_delta, delta_stats
from syncengine.planner import execute_plan, plan_sync


class ChecksumTests(unittest.TestCase):
    def test_roll_matches_recompute(self):
        data = bytes(range(256)) * 4
        window = 64
        weak = rolling_checksum(data[:window])
        for i in range(200):
            weak = roll(weak, data[i], data[i + window], window)
            self.assertEqual(weak, rolling_checksum(data[i + 1:i + 1 + window]))

    def test_signature_blocks(self):
        sigs = signature(b"x" * 2500, chunk_size=1024)
        self.assertEqual([s.length for s in sigs], [1024, 1024, 452])


class DeltaTests(unittest.TestCase):
    def roundtrip(self, old, new, chunk=64):
        ops = compute_delta(old, new, chunk)
        self.assertEqual(apply_delta(old, ops), new)
        return ops

    def test_identical_file_all_copies(self):
        data = b"hello world " * 100
        ops = self.roundtrip(data, data)
        self.assertEqual(delta_stats(ops, len(data))["literal_bytes"], len(data) % 64)

    def test_insertion_in_middle(self):
        old = bytes(range(256)) * 8
        new = old[:500] + b"INSERTED-TEXT" + old[500:]
        ops = self.roundtrip(old, new)
        # most of the file should be copied, not re-sent
        self.assertLess(delta_stats(ops, len(new))["literal_bytes"], 300)

    def test_empty_new_and_empty_old(self):
        self.roundtrip(b"abc" * 100, b"")
        self.roundtrip(b"", b"brand new content")

    def test_completely_different(self):
        self.roundtrip(b"a" * 500, b"b" * 500)

    def test_bad_copy_op_rejected(self):
        with self.assertRaises(ValueError):
            apply_delta(b"short", [("copy", 100, 10)])


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "src")
        self.dst = os.path.join(self.tmp.name, "dst")
        os.makedirs(self.src); os.makedirs(self.dst)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, root, name, content, mtime=None):
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
        if mtime:
            os.utime(path, (mtime, mtime))

    def test_copy_update_unchanged(self):
        self.write(self.src, "new.txt", "new")
        self.write(self.src, "same.txt", "same")
        self.write(self.dst, "same.txt", "same")
        self.write(self.src, "changed.txt", "v2-longer", mtime=time.time())
        self.write(self.dst, "changed.txt", "v1", mtime=time.time() - 100)
        actions = {e.rel: e.action for e in plan_sync(self.src, self.dst)}
        self.assertEqual(actions, {"new.txt": "copy", "same.txt": "unchanged",
                                   "changed.txt": "update"})

    def test_conflict_strategies(self):
        self.write(self.src, "f.txt", "source", mtime=time.time() - 100)
        self.write(self.dst, "f.txt", "destination newer", mtime=time.time())
        self.assertEqual(plan_sync(self.src, self.dst, "skip")[0].action, "skip-conflict")
        self.assertEqual(plan_sync(self.src, self.dst, "source-wins")[0].action, "update")
        self.assertEqual(plan_sync(self.src, self.dst, "keep-both")[0].action, "conflict")

    def test_keep_both_preserves_destination(self):
        self.write(self.src, "f.txt", "source", mtime=time.time() - 100)
        self.write(self.dst, "f.txt", "destination", mtime=time.time())
        execute_plan(self.src, self.dst, plan_sync(self.src, self.dst, "keep-both"))
        with open(os.path.join(self.dst, "f.txt")) as fh:
            self.assertEqual(fh.read(), "source")
        with open(os.path.join(self.dst, "f.txt.conflict")) as fh:
            self.assertEqual(fh.read(), "destination")

    def test_dry_run_touches_nothing(self):
        self.write(self.src, "new.txt", "new")
        lines = execute_plan(self.src, self.dst, plan_sync(self.src, self.dst), dry_run=True)
        self.assertTrue(any("dry-run" in ln for ln in lines))
        self.assertFalse(os.path.exists(os.path.join(self.dst, "new.txt")))

    def test_delete_only_when_asked(self):
        self.write(self.dst, "extra.txt", "extra")
        self.assertEqual(plan_sync(self.src, self.dst), [])
        self.assertEqual(plan_sync(self.src, self.dst, delete=True)[0].action, "delete")


if __name__ == "__main__":
    unittest.main()
