"""Loading hyphenated scripts as modules, and reads that may fail."""

import importlib.util, os


def load_script(name):
    return load_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), name))


def load_path(path):
    spec = importlib.util.spec_from_file_location(os.path.basename(path).replace(".py", ""), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def readable(read, path):
    """What read gives for path, or nothing when it cannot be read."""
    try:
        return read(path)
    except (SystemExit, OSError, UnicodeDecodeError):
        return []
