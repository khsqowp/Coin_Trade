import csv
import hashlib
import io
import os
import tempfile
from concurrent.futures.process import BrokenProcessPool
from functools import partial
from pathlib import Path

import s3_delete as delete
import s3_pull_fast as fast

TAG = hashlib.md5(b"abc").hexdigest()
GOOD = [("sub/a", 3, TAG), ("multi", 3, "abc-2"), ("dir/", 0, TAG)]


class Fake:
    def __init__(self, items, mode=""):
        self.items, self.mode, self.calls, self.version = items, mode, [], None

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        return self

    def paginate(self, Bucket):
        assert Bucket == fast.B
        yield {"Contents": [dict(Key=k, Size=n, ETag=f'"{t}"') for k, n, t in self.items]}

    def get_object(self, **kw):
        if self.mode == "crash":
            os._exit(7)
        if self.mode == "skip":
            raise AssertionError("unexpected download")
        return {"Body": io.BytesIO(b"abc")}

    def get_bucket_versioning(self, **kw):
        return {"Status": self.version}

    def delete_objects(self, Bucket, Delete):
        self.calls.append(len(Delete["Objects"]))
        return {"Errors": [{"Code": "AccessDenied"}]}

    def abort_multipart_upload(self, **kw):
        self.calls.append("abort")

    def delete_bucket(self, **kw):
        self.calls.append("bucket")


def test():
    root = Path(tempfile.mkdtemp(dir=Path(__file__).resolve().parent))
    dest = root / "bucket"
    manifest = root / "bucket.manifest.csv"

    def pull(items, mode=""):
        return fast.run(dest, partial(Fake, items, mode), 2, 2)

    assert pull(GOOD) == 0
    assert pull(GOOD, "skip") == 0
    saved = manifest.read_bytes()
    try:
        pull([("crash", 3, TAG)], "crash")
    except BrokenProcessPool:
        assert manifest.read_bytes() == saved
    else:
        raise AssertionError("worker crash ignored")

    s3 = Fake(GOOD)
    assert delete.run(s3, dest) == 0 and not s3.calls
    for extra in [[("new", 3, TAG)], [("sub/a", 3, "changed")]]:
        s3.items = extra
        assert delete.run(s3, dest, True) and not s3.calls
    s3.items = GOOD
    for s3.version in ("Enabled", "Suspended"):
        assert delete.run(s3, dest, True) and not s3.calls
    s3.version = None
    (dest / "multi").write_bytes(b"x")
    assert delete.run(s3, dest, True) and not s3.calls
    (dest / "link").symlink_to(root)
    assert pull([("bad", 3, "wrong"), ("../escape", 3, TAG), ("link/out", 3, TAG)])
    with manifest.open() as f:
        results = [row["verified"] for row in csv.DictReader(f)]
    assert results[0] == "MISMATCH" and all(x not in fast.OK for x in results)
    assert not (root / "escape").exists() and not (root / "out").exists()
    s3.items = [(f"{i}/", 0, TAG) for i in range(1001)]
    assert pull(s3.items) == 0
    assert delete.run(s3, dest, True) and s3.calls == [1000]
    print("PASS")


if __name__ == "__main__":
    test()
