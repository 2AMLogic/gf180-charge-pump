"""Helpers shared by the `sim/tests` modules: load a script by path as a module, digest bytes."""

import hashlib
import importlib.util
import sys


def load(name, path, register=False):
    """Return the script at `path` as the module `name`.

    `register` also binds the module in `sys.modules` before its body runs, as an import does.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    if register:
        sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def sha256_hex(data):
    """Return the lowercase hex SHA-256 digest of `data`."""
    return hashlib.sha256(data).hexdigest()
