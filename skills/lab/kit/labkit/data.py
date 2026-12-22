"""Stored files the lab may read: a bucket's folders the researcher listed, and nothing else (docs/14).

Agents never hold the login. They name a file; this module builds the command, and it knows only two: list a folder, and copy
one object to stdout. It runs on the host the store goes through (`via`), under the researcher's login there. Nothing here
writes to a bucket or deletes from one.

A file opens only if it is in the index (the allowed folders' names and sizes, kept in state/data/), is small enough, is text
or a figure, and doesn't look like it holds a login. It is saved in the experiment's data/ folder, and data/opened.jsonl
records what was read, when, by whom and its hash. A result can't be opened for an experiment that isn't registered, unless
the runner says why (`--peek`), which the log and the registration then show.
"""

from __future__ import annotations

import base64
import binascii
import fnmatch
import gzip
import io
import json
import os
import re
import shlex
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor

from .util import clean, die, file_lock, hours_since, iso, plural, read_jsonl, sha256_bytes

DEFAULTS = {"max_file_mb": 25, "max_day_mb": 500, "refresh_hours": 6}
MAX_FILES = 30  # per call
# how a run was set up, not what it found: open before registration, so a design can be checked against it
SETUP = ("COMPLETE", "config.json", "generation_config.json", "*.yaml", "*.yml", "tokenizer*.json", "special_tokens_map.json",
         "vocab.json", "merges.txt", "MANIFEST*", "*.py", "*.sh")
TEXT = {".json", ".jsonl", ".yaml", ".yml", ".txt", ".md", ".tsv", ".csv", ".log", ".out", ".err", ".toml", ".cfg", ".ini", ".py", ".sh"}
FIGURES = {".png", ".svg", ".pdf"}
LOGIN_NAMES = re.compile(r"(^|/)\.(env|aws|ssh|gnupg|config|kube|docker|modal|git-credentials|\w*rc|\w*history)([./]|$)"
                         r"|credential|secret|passw|private[_-]?key|\.(pem|key|p12|pfx|kdbx)$|(^|/)id_(rsa|dsa|ecdsa|ed25519)"
                         r"|(^|/)(\w+[_-])?(token|api[_-]?keys?)(\.(txt|json|ya?ml))?$", re.I)
LOGINS = [("an AWS key", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"), ("a private key", r"-----BEGIN [A-Z ]*PRIVATE KEY"),
          ("a Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"), ("an API key", r"\bsk-[A-Za-z0-9_-]{20,}"),
          ("a GitHub token", r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{20,})"), ("a Slack token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
          ("a login inside a web address", r"://[^/\s:@\"']+:[^/\s@\"']+@"),
          ("a password or key setting", r"(?i)\b[\w-]*(api_?key|secret|password|access_?token|secret_access_key)[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9/+_-]{16,}")]
LS_LINE = re.compile(r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)\s+(\d+) (.+)$")


# ---------------------------------------------------------------- stores: what the researcher allowed

def stores(lab):
    out = {}
    for name, s in ((lab.config.get("data") or {}).get("stores") or {}).items():
        m = re.fullmatch(r"s3://([a-z0-9][a-z0-9.-]{1,61}[a-z0-9])/?", str(s.get("url", "")))
        if not m or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
            die(f"data.stores.{name}: a store has a short lowercase name and a url like s3://bucket (folders go in `folders`)")
        folders = [str(f) for f in s.get("folders") or []]
        bad = [f for f in folders if not re.fullmatch(r"\w[\w.=-]*(/[\w.=-]+)*[/*]?", f) or ".." in f]
        if not folders or bad:
            die(f"data.stores.{name}.folders lists what agents may read, like [\"runs/\", \"RUN-*\"]" + (f"; not {bad[0]!r}" if bad else ""))
        out[name] = {**DEFAULTS, **s, "name": name, "bucket": m.group(1), "via": str(s.get("via") or ""),
                     "prefixes": [f[:-1] if f.endswith("*") else f.rstrip("/") + "/" for f in folders]}
    return out


def parse_ref(lab, ref):
    """`team/RUN-2186/run/x.json` or `s3://bucket/RUN-2186/run/x.json` -> (store, key). The key may be a folder or a pattern."""
    all_, ref = stores(lab), str(ref).strip()
    if not all_:
        die("this lab reads no stored files. The researcher allows some in lab.json under data.stores (docs/14)")
    s = next((s for s in all_.values() if ref == f"s3://{s['bucket']}" or ref.startswith(f"s3://{s['bucket']}/")), None)
    key = ref[len(f"s3://{s['bucket']}"):] if s else ref.partition("/")[2]
    s = s or all_.get(ref.partition("/")[0])
    if not s:
        die(f"{ref}: start with a store's name ({', '.join(all_)}), as `lab.py data find` prints it")
    return s, key.lstrip("/")


def _run(lab, store, command, timeout):
    """One read command, where the store's login is."""
    try:
        if not store["via"]:
            return subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=timeout)
        from .ops import _clusters, ssh
        return ssh((_clusters(lab).get(store["via"]) or {}).get("host") or store["via"], command, timeout=timeout)
    except subprocess.TimeoutExpired:
        die(f"{store['name']} didn't answer in {timeout} seconds; try again later")


def _why(stderr):
    """What went wrong, without the account it names."""
    return re.sub(r"arn:aws\S*|\b\d{12}\b", "(account)", clean(stderr))[:200]


# ---------------------------------------------------------------- the index: every allowed file's name, size and time

def _index_path(lab, store):
    return lab.state / "data" / f"{store['name']}.tsv.gz"


def _read_index(lab, store):
    try:
        with gzip.open(_index_path(lab, store), "rt") as fh:
            meta = json.loads(fh.readline())
            rows = [(k, int(n), t) for t, n, k in (line.rstrip("\n").split("\t", 2) for line in fh)]
    except (FileNotFoundError, EOFError, ValueError, OSError):
        return None, []
    # the folders may have been narrowed since
    return meta, [r for r in rows if r[0].startswith(tuple(store["prefixes"]))]


def _fresh(meta, store, hours):
    return bool(meta) and meta.get("prefixes") == store["prefixes"] and meta.get("bucket") == store["bucket"] \
        and hours_since(meta["at"]) < hours


def index(lab, store, fresh=False):
    """(rows, when they were listed, a warning). Listed again once older than `refresh_hours`; `fresh` asks for one now."""
    hours = min(0.1, float(store["refresh_hours"])) if fresh else float(store["refresh_hours"])
    meta, rows = _read_index(lab, store)
    if _fresh(meta, store, hours):
        return rows, meta["at"], ""
    path = _index_path(lab, store)
    with file_lock(path):
        meta, rows = _read_index(lab, store)  # another agent may have just listed it
        if _fresh(meta, store, hours):
            return rows, meta["at"], ""
        new, at = [], iso()
        for p in store["prefixes"]:
            r = _run(lab, store, f"TZ=UTC aws s3 ls --recursive {shlex.quote('s3://' + store['bucket'] + '/' + p)}", 300)
            if r.returncode and (r.stderr.strip() or r.stdout.strip()):  # a folder with nothing in it is a plain 1
                why = _why(r.stderr) or "the listing stopped halfway"
                if not meta:
                    die(f"can't list {store['name']}{' through ' + store['via'] if store['via'] else ''}: {why}")
                return rows, meta["at"], f"couldn't list {store['name']} again ({why}); this is the listing of {meta['at'][:16]}"
            for line in r.stdout.splitlines():
                m = LS_LINE.match(line)
                if m and not m.group(4).endswith("/") and "\t" not in m.group(4):
                    new.append((m.group(4), int(m.group(3)), f"{m.group(1)}T{m.group(2)}Z"))
        new = sorted(set(new))
        (path.parent / ".gitignore").write_text("*\n")  # derived: listed again when needed
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        with gzip.open(tmp, "wt") as fh:
            fh.write(json.dumps({"store": store["name"], "bucket": store["bucket"], "prefixes": store["prefixes"], "at": at}) + "\n")
            fh.writelines(f"{t}\t{n}\t{k}\n" for k, n, t in new)
        os.replace(tmp, path)
        return new, at, ""


def kind(key, store=None):
    """setup, result, file (weights and other binaries: for jobs, not for reading), or login (never)."""
    name = key.rsplit("/", 1)[-1]
    if LOGIN_NAMES.search(key):
        return "login"
    if any(fnmatch.fnmatchcase(name, p) for p in SETUP + tuple((store or {}).get("setup") or ())):
        return "setup"
    ext = os.path.splitext(name[:-3] if name.endswith(".gz") else name)[1].lower()
    return "result" if ext in TEXT or ext in FIGURES and not name.endswith(".gz") else "file"


def size(n):
    for unit, d in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if n >= d:
            return f"{n / d:.1f} {unit}"
    return f"{n} B"


def _natural(s):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]


def runs(rows):
    """Files grouped into runs: a folder that holds checkpoints/, COMPLETE or resolved.yaml, with all that is under it and its
    saves. Anything else counts under its own folder."""
    roots = {k.partition("/checkpoints/")[0] for k, _, _ in rows if "/checkpoints/" in k}
    roots |= {k.rpartition("/")[0] for k, _, _ in rows if k.endswith(("/COMPLETE", "/resolved.yaml"))}
    out = {}
    for k, n, _ in rows:
        folder = k.rpartition("/")[0]
        parts = folder.split("/")
        run = next((r for r in ("/".join(parts[:i]) for i in range(1, len(parts) + 1)) if r in roots), folder)
        r = out.setdefault(run, {"run": run, "files": 0, "bytes": 0, "complete": False, "saves": {}})
        r["files"], r["bytes"] = r["files"] + 1, r["bytes"] + n
        r["complete"] = r["complete"] or k == f"{run}/COMPLETE"
        if k.startswith(f"{run}/checkpoints/"):
            save, _, name = k[len(run) + 13:].partition("/")
            if name:
                r["saves"][save] = r["saves"].get(save, False) or name.endswith((".safetensors", "pytorch_model.bin"))
    for r in out.values():
        r["saves"] = {k: r["saves"][k] for k in sorted(r["saves"], key=_natural)}
    return [out[k] for k in sorted(out)]


def find(lab, terms, fresh=False, files=False):
    """Runs (or files) whose path has every word; a word with * is a pattern on the whole path."""
    pats = [re.compile(fnmatch.translate(f"*{w}*"), re.I) for w in terms]
    hits, notes = [], []
    for s in stores(lab).values():
        rows, at, warn = index(lab, s, fresh)
        notes.append(warn or f"{s['name']} as listed {at[:16]}Z")
        if files:
            hits += [(s, r) for r in rows if all(p.match(f"{s['name']}/{r[0]}") for p in pats)]
        else:
            hits += [(s, r) for r in runs(rows) if all(p.match(f"{s['name']}/{r['run']}") for p in pats)]
    return hits, notes


def ls(lab, ref, fresh=False):
    """What is directly inside a folder: (folders with their file counts and sizes, files, a note)."""
    s, key = parse_ref(lab, ref)
    rows, at, warn = index(lab, s, fresh)
    base = key.rstrip("/") + "/" if key else ""
    dirs, files = {}, []
    for k, n, t in rows:
        if k == key:
            files.append((k, n, t, kind(k, s)))
        elif k.startswith(base):
            head, sep, _ = k[len(base):].partition("/")
            if sep:
                d = dirs.setdefault(base + head + "/", [0, 0])
                d[0], d[1] = d[0] + 1, d[1] + n
            else:
                files.append((k, n, t, kind(k, s)))
    if not dirs and not files:
        die(f"nothing at {s['name']}/{key} in the folders this lab may read ({', '.join(s['folders'])}), as listed {at[:16]}Z")
    return s, dirs, files, warn or f"as listed {at[:16]}Z"


# ---------------------------------------------------------------- opening a file for an experiment

def opened(d):
    """Every stored file an experiment has opened, oldest first."""
    return read_jsonl(d / "data" / "opened.jsonl")


def opened_today(lab):
    day = iso()[:10]
    return [dict(r, exp=d.name.split("-")[0]) for h in lab.homes() for d in h.exp_dirs() for r in opened(d) if r["at"][:10] == day]


def _may_open(card, k, peek):
    if k != "setup" and not card.get("registered") and not peek:
        die(f"{card['id']} isn't registered, and this is a result: reading it first would make the test post hoc. Setup files "
            "(configs, resolved.yaml) and `data ls`/`data find` are open now. If the design can't be written without it, add "
            "--peek \"why\": the log and the registration will show it")


def for_job(home, eid, refs):
    """[(address, path, bytes)]: every stored file these refs name, for a job of this experiment to read. A ref is a file, a
    folder or a pattern. The job copies this list and nothing else, so what was checked is what it gets."""
    from .model import load_card
    card, out = load_card(home.exp_dir(eid)), {}
    for ref in refs:
        s, key = parse_ref(home.lab, ref)
        rows, at, _ = index(home.lab, s)
        key = key.rstrip("/")
        under = [(k, n) for k, n, _ in rows if (fnmatch.fnmatchcase(k, key) if "*" in key else k == key or k.startswith(key + "/"))] if key else []
        if not under:
            die(f"{ref} isn't in the folders this lab may read ({', '.join(s['folders'])}), as listed {at[:16]}Z")
        for k, n in under:
            what = kind(k, s)
            if what == "login":
                die(f"{ref} has a file that looks like it holds a login: {k}. Name a smaller folder, or a pattern such as {s['name']}/{key.split('*')[0].rstrip('/')}/*.json")
            if ".." in k.split("/") or not k.isprintable():
                die(f"{ref} has a file name a job can't take: {k!r}")
            _may_open(card, what, "")
            out[s["name"], k] = (f"s3://{s['bucket']}/{k}", f"{s['name']}/{k}", n)
    return [out[k] for k in sorted(out)]


def _expand(lab, refs, fresh):
    """The files the refs name, each one a line of the index: what isn't listed can't be opened."""
    picked, listed = [], {}
    for ref in refs:
        s, key = parse_ref(lab, ref)
        if s["name"] not in listed:
            rows, at, _ = index(lab, s, fresh)
            listed[s["name"]] = ({k: (n, t) for k, n, t in rows}, at)
        rows, at = listed[s["name"]]
        keys = fnmatch.filter(rows, key) if "*" in key else [key] if key in rows else []
        if not keys:
            folder = any(k.startswith(key.rstrip("/") + "/") for k in rows)
            die(f"{s['name']}/{key} is a folder: name a file in it (`lab.py data ls {s['name']}/{key}`)" if folder else
                f"no file {s['name']}/{key} in the folders this lab may read, as listed {at[:16]}Z. `lab.py data find <words>` searches "
                "them; --fresh lists them again")
        picked += [(s, k, *rows[k]) for k in keys if (s, k, *rows[k]) not in picked]
    return picked


def _fetch(lab, store, key, want):
    r = _run(lab, store, f"aws s3 cp --only-show-errors {shlex.quote('s3://' + store['bucket'] + '/' + key)} - | head -c {want + 1} | base64", 100)
    try:
        body = base64.b64decode(r.stdout)
    except binascii.Error:
        body = b""
    if len(body) != want:  # head hides a failed copy: the size gives it away
        return None, _why(r.stderr) or "it changed since it was listed; try again with --fresh"
    return body, ""


def _unpack(body, cap):
    """The text inside a .gz, or None when it is damaged or unpacks to more than `cap` bytes."""
    try:
        with gzip.open(io.BytesIO(body)) as fh:
            out = fh.read(cap + 1)
    except (OSError, EOFError, zlib.error):
        return None
    return out if len(out) <= cap else None


def _login_in(body):
    text = body.decode("utf-8", "replace")
    for what, pat in LOGINS:
        m = re.search(pat, text)
        if m:
            return f"{what} (line {text.count(chr(10), 0, m.start()) + 1})"
    return ""


def get(home, eid, refs, peek="", fresh=False, force=False):
    """Copy small files into the experiment's data/ folder and record it. Returns [(path, "new" | "here")]."""
    from .experiments import open_exp
    from .model import caller, exp_log
    lab, (d, card) = home.lab, open_exp(home, eid, force)
    files = _expand(lab, refs, fresh)
    if len(files) > MAX_FILES:
        die(f"that names {len(files)} files; open at most {MAX_FILES} at a time")
    have = {(r["ref"], r["bytes"], r["modified"]): r for r in opened(d)}
    todo, out = [], []
    for s, key, n, t in files:
        ref, k = f"{s['name']}/{key}", kind(key, s)
        if k == "login":
            die(f"{ref} looks like it holds a login; agents don't open those")
        if k == "file":
            die(f"{ref} ({size(n)}) isn't text or a figure, so it isn't copied here. A job can read it where it is")
        if n > float(s["max_file_mb"]) * 1e6:
            die(f"{ref} is {size(n)}, over the {s['max_file_mb']:g} MB this store allows (data.stores.{s['name']}.max_file_mb). A job can "
                "read it where it is")
        if any(p in ("", ".", "..") or len(p) > 200 for p in key.split("/")) or not key.isprintable():
            die(f"{ref} has a name this computer can't save safely")
        _may_open(card, k, peek)
        path = d / "data" / s["name"] / (key[:-3] if key.endswith(".gz") else key)  # saved unpacked: agents read text
        if (ref, n, t) in have and path.exists():
            out.append((path, "here"))
        else:
            todo.append((s, key, n, t, k, path))
    today, new = sum(r["bytes"] for r in opened_today(lab)), sum(x[2] for x in todo)
    cap = min((float(s["max_day_mb"]) for s, *_ in todo), default=0)
    if todo and today + new > cap * 1e6:
        die(f"that is {size(new)} on top of {size(today)} read today, over the {cap:g} MB a day this lab may copy. Open fewer, or wait "
            "for tomorrow (UTC)")
    with ThreadPoolExecutor(4) as pool:
        bodies = list(pool.map(lambda x: _fetch(lab, x[0], x[1], x[2]), todo))
    failed, saved = [], []
    for (s, key, n, t, k, path), (body, err) in zip(todo, bodies):
        ref, text = f"{s['name']}/{key}", body
        if body is not None and key.endswith(".gz"):
            text = _unpack(body, int(float(s["max_file_mb"]) * 1e6))
            if text is None:
                body, err = None, f"damaged, or over {s['max_file_mb']:g} MB once unpacked"
        login = _login_in(text) if body is not None else ""
        if body is None or login:
            failed.append(f"{ref}: {err}" if body is None else f"{ref}: not saved, it looks like it holds {login}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name[:150]}.{os.getpid()}.tmp")
        tmp.write_bytes(text)
        tmp.chmod(0o444)  # a copy of a record: nobody edits it
        os.replace(tmp, path)
        rec = {"at": iso(), "by": caller().agent, "ref": ref, "bytes": n, "modified": t, "sha256": sha256_bytes(body), "kind": k}
        if k != "setup" and not card.get("registered"):
            rec["before_registration"] = clean(peek)
        saved.append(rec)
        out.append((path, "new"))
    if saved:
        gi = d / "data" / ".gitignore"  # the record stays in git; the copies can be fetched again
        if not gi.exists():
            gi.write_text("*\n!.gitignore\n!opened.jsonl\n")
        log = d / "data" / "opened.jsonl"
        with file_lock(log), open(log, "a") as fh:
            fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in saved)
        early = [r for r in saved if "before_registration" in r]
        names = ", ".join(r["ref"] for r in saved[:3]) + (f" and {len(saved) - 3} more" if len(saved) > 3 else "")
        exp_log(home, d, "Note", f"opened {plural(len(saved), 'stored file')}: {names}" +
                (f". Before registration: {clean(peek)}" if early else ""))
    if failed:
        die("; ".join(failed) + (f". {plural(len(saved), 'other file')} saved" if saved else ""))
    return out
