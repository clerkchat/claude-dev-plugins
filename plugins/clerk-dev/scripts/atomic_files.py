"""Whole-file writes: a reader sees the old file or the finished one, never a half-written file."""

import os, secrets


REQUIRED = object()


def read_text(path, missing=REQUIRED, strip=False):
    """The text of the file at path. An empty path or a file that does not exist
    raises FileNotFoundError, unless missing is given, which is returned instead."""
    if not path or not os.path.exists(path):
        if missing is REQUIRED:
            raise FileNotFoundError(path or "empty path")
        return missing
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return text.strip() if strip else text


def write_atomic(path, text, mode=0o600, exclusive=False):
    """Write text to path through a finished temporary file beside it. The new file's
    mode is mode less the umask. Replaces an existing file, or with exclusive raises
    FileExistsError and leaves it alone."""
    path = os.path.abspath(path)
    partial = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.{secrets.token_hex(4)}")
    try:
        with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w", encoding="utf-8") as f:
            f.write(text)
        if exclusive:
            os.link(partial, path)
        else:
            os.replace(partial, path)
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    write_atomic(path, text, mode=0o666)
