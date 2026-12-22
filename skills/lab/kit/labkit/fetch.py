"""Run on the cluster by the kit: print a tar of a finished job's results. fetch.py <MB in all> <MB a file>

Links are never followed, so a job can't hand back a file it couldn't read itself. What is too big stays, and is listed.
"""
import io
import os
import sys
import tarfile

here = os.path.dirname(os.path.abspath(__file__))
out, total, each = os.path.join(here, "out"), int(sys.argv[1]) << 20, int(sys.argv[2]) << 20
files, left, used = [], [], 0
for d, dirs, names in os.walk(out, followlinks=False):
    dirs[:] = sorted(x for x in dirs if not os.path.islink(os.path.join(d, x)))
    for n in sorted(names):
        p = os.path.join(d, n)
        if os.path.isfile(p) and not os.path.islink(p):
            files.append((os.path.getsize(p), os.path.relpath(p, out)))
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
    for size, rel in sorted(files):  # the small ones first: they are the results
        if size > each or used + size > total or len(left) + 1 > 5000:
            left.append(f"{size / 1e6:.1f} MB  {rel}")
            continue
        used += size
        info = tarfile.TarInfo(rel)
        info.size = size
        with open(os.path.join(out, rel), "rb") as fh:
            tar.addfile(info, fh)
    if left:
        text = (f"Too big to bring back. Still in {out}:\n" + "\n".join(left) + "\n").encode()
        info = tarfile.TarInfo("TOO-BIG-TO-BRING-BACK.txt")
        info.size = len(text)
        tar.addfile(info, io.BytesIO(text))
