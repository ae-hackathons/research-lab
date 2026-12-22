"""Small helpers shared by every module: time, files, locks, text."""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path


class LabError(Exception):
    """A refusal or failure with a message meant for the person or agent at the keyboard."""


def die(msg):
    raise LabError(msg)


# ---------------------------------------------------------------- time
# LAB_NOW pins the clock (tests, the hackathon replay). Times are UTC, ISO 8601, to the second.

def now():
    pinned = os.environ.get("LAB_NOW")
    if pinned:
        t = parse_time(pinned)
        if t:
            return t
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def iso(t=None):
    return (t or now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(s):
    if not s:
        return None
    if isinstance(s, dt.datetime):
        return s if s.tzinfo else s.replace(tzinfo=dt.timezone.utc)
    s = str(s).strip().replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        s += "T00:00:00+00:00"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(\+00:00)?", s):
        s = s.replace("+00:00", "") + ":00+00:00"
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def hours_since(s, ref=None):
    t = parse_time(s)
    if not t:
        return None
    return ((ref or now()) - t).total_seconds() / 3600


def parse_due(text, ref=None):
    """'2h', '30m', '1d', 'HH:MM' (next occurrence, UTC) or an ISO time -> ISO string."""
    ref = ref or now()
    text = str(text).strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([mhd])", text)
    if m:
        n, unit = float(m.group(1)), m.group(2)
        delta = {"m": dt.timedelta(minutes=n), "h": dt.timedelta(hours=n), "d": dt.timedelta(days=n)}[unit]
        return iso(ref + delta)
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if m:
        t = ref.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0)
        if t <= ref:
            t += dt.timedelta(days=1)
        return iso(t)
    t = parse_time(text)
    if not t:
        die(f"can't read the time {text!r}: use 2h, 30m, 1d, HH:MM or an ISO time")
    return iso(t)


# ---------------------------------------------------------------- files

def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as e:
        die(f"{path} is not valid JSON ({e}); fix it or restore it from git")


def write_json(path, data):
    write_text(path, json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


@contextlib.contextmanager
def file_lock(path):
    """An exclusive lock held on a sidecar file, so appends and read-modify-writes from many agents serialize."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(f".{path.name}.lock"), "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def append_line(path, line):
    path = Path(path)
    with file_lock(path):
        with open(path, "a") as fh:
            fh.write(line.rstrip("\n") + "\n")


def append_jsonl(path, obj):
    append_line(path, json.dumps(obj, ensure_ascii=False))


def read_jsonl(path):
    out = []
    try:
        with open(path) as fh:
            for n, line in enumerate(fh, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    die(f"{path} line {n} is not valid JSON")
    except FileNotFoundError:
        pass
    return out


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    try:
        return sha256_bytes(Path(path).read_bytes())
    except FileNotFoundError:
        return ""


# ---------------------------------------------------------------- text

def clean(text):
    return " ".join(str(text or "").split())


def words(text):
    return len(clean(text).split()) if text else 0


def sentences(text):
    parts = [p for p in re.split(r"(?<=[.!?])\s+", clean(text)) if p.strip()]
    return len(parts)


def slugify(text, n=48):
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:n].strip("-")
    if not s:
        die("a slug needs letters or digits")
    return s


STOP = set("""a an the and or but if then than that this these those of in on at to for from by with as is are was were be
been being it its into over under not no yes do does did can could should would may might will shall we our you your they
their he she his her them what which who whom whose when where why how all any each every some such more most less few
same other own only very also just so too up down out about again once here there both either neither""".split())


def tokens(text):
    out = set()
    for w in re.findall(r"[a-z0-9][a-z0-9\-]{2,}", str(text).lower()):
        out.add(w)
        if "-" in w:
            out.update(p for p in w.split("-") if len(p) > 2)
    return {w for w in out if w not in STOP}


def jaccard(a, b):
    a, b = (a if isinstance(a, set) else tokens(a)), (b if isinstance(b, set) else tokens(b))
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def fmt(v):
    """A number as people write it: +0.31, 0.215, 1,152."""
    if isinstance(v, bool) or v is None:
        return str(v)
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, float):
        if v != 0 and abs(v) < 0.001:
            return f"{v:.2e}"
        s = f"{v:.3f}".rstrip("0").rstrip(".")
        return s if s not in ("-0", "") else "0"
    return str(v)


def signed(v):
    s = fmt(v)
    return s if s.startswith("-") or s == "0" else "+" + s


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")
