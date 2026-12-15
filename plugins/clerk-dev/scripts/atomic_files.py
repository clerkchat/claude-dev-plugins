"""Whole-file writes: a reader sees the old file or the finished one, never a half-written file."""

import os, secrets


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
