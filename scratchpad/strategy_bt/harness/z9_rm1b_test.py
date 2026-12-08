"""Replay the published RM1B TRAIN scores without overwriting the receipt."""
from hashlib import sha256
from k3_evaluate import RM1B_SHA
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import rm1b_rescore as rescore


class Capture:
    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False

    def write(self, payload):
        self.result = json.loads(payload)


class RM1BRegression(unittest.TestCase):
    def test_published_scores(self):
        raw = rescore._read_rel(rescore.OUTPUT)
        self.assertEqual(sha256(raw).hexdigest(),
                         "712b9a64f1f0da30aa6bc3aa86ba08c24f85eb23de752df0ce43d7e28c5dbdd3")
        baseline = json.loads(raw)
        manifest = rescore._read_rel(rescore.MANIFEST)
        self.assertEqual(sha256(manifest).hexdigest(), RM1B_SHA)
        self.assertEqual(sha256(manifest).hexdigest(), baseline["rm1b_manifest_sha256"])
        capture = Capture()
        fdopen = rescore.os.fdopen
        io = SimpleNamespace(**vars(rescore.os))
        io.fdopen = lambda fd, mode: capture if fd == -1 else fdopen(fd, mode)
        with patch.object(rescore, "create_exclusive_data_file", return_value=-1), \
             patch.object(rescore, "os", io):
            rescore.main()
        self.assertEqual(capture.result, baseline)


if __name__ == "__main__":
    unittest.main()
