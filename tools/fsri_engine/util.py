"""Shared helpers: paths, canonical JSON, hashing, atomic writes and an exclusive run lock."""
import hashlib
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEBSITE = ROOT / "website"
REGISTRY = WEBSITE / "registry"
SCHEMAS = WEBSITE / "schemas"
CONTENT = WEBSITE / "content"
TEMPLATES = WEBSITE / "templates"
ASSETS = WEBSITE / "assets"
LANGS = ("en", "sv")


def canonical(obj):
    """Canonical JSON: sorted keys, no insignificant whitespace, UTF-8. Basis of every content hash."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_text(text):
    return sha256_bytes(text.encode("utf-8"))


def sha256_obj(obj):
    return sha256_text(canonical(obj))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump_json(obj):
    """Stable, human-readable JSON used for every versioned file the engine writes."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def write_atomic(path, text):
    """Write a file atomically and only if the content changed. Returns True when the file changed."""
    path = Path(path)
    data = text.encode("utf-8") if isinstance(text, str) else text
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + str(os.getpid()))
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return True


class LockBusy(RuntimeError):
    pass


@contextmanager
def run_lock(name, stale_after=3600, lock_dir=None):
    """Exclusive, cross-process lock (O_EXCL lock file). Concurrent runs fail fast instead of racing.

    A lock older than `stale_after` seconds is treated as left over from a crashed run and replaced.
    """
    lock_dir = Path(lock_dir or (ROOT / ".fsri-locks"))
    lock_dir.mkdir(parents=True, exist_ok=True)
    path = lock_dir / f"{name}.lock"
    try:
        if path.exists() and time.time() - path.stat().st_mtime > stale_after:
            path.unlink()
    except OSError:
        pass
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise LockBusy(f"another '{name}' run holds {path}") from exc
    try:
        os.write(fd, f"{os.getpid()}\n".encode())
        os.close(fd)
        yield path
    finally:
        try:
            path.unlink()
        except OSError:
            pass


def source_date():
    """Build timestamp. Taken from SOURCE_DATE_EPOCH or the registry, never the wall clock, so builds are reproducible."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        return time.strftime("%Y-%m-%d", time.gmtime(int(epoch)))
    return None
