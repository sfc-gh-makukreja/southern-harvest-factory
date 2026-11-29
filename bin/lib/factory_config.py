#!/usr/bin/env python3
"""Reads factory.toml for the crew's scripts, so nothing in bin/ hard-codes one person's setup.

Python:  sys.path.insert(0, <pack>/bin/lib); import factory_config as fc
         fc.ROOT                      the pack root (this file's grandparent's parent)
         fc.get("jira.project")    one value; exits with a clear message if a required one is unset
         fc.load()                    the whole config, defaults filled in
Shell:   bin/lib/factory_config.py get jira.project
         bin/lib/factory_config.py check                        exit 1 and say what's missing

Defaults come from factory.toml.example; factory.toml (yours, never in git) overrides them. FACTORY_CONFIG points
at another file (tests use it). Works on the Mac's stock Python 3.9: tomli is bundled in bin/lib/vendor.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
EXAMPLE = os.path.join(ROOT, "factory.toml.example")

try:
    import tomllib  # Python 3.11+
except ImportError:
    sys.path.insert(0, os.path.join(HERE, "vendor"))
    import tomli as tomllib

# Values that have no sensible default: setup asks for them.
REQUIRED = ["me.name", "me.github", "me.branch_prefix"]
_cache = None


def path():
    return os.environ.get("FACTORY_CONFIG") or os.path.join(ROOT, "factory.toml")


def _merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def load():
    global _cache
    if _cache is None:
        with open(EXAMPLE, "rb") as f:
            cfg = tomllib.load(f)
        if os.path.exists(path()):
            with open(path(), "rb") as f:
                cfg = _merge(cfg, tomllib.load(f))
        _cache = cfg
    return _cache


def _lookup(key):
    v = load()
    for part in key.split("."):
        if not isinstance(v, dict) or part not in v:
            return None
        v = v[part]
    return v


def missing():
    out = [k for k in REQUIRED if _lookup(k) in (None, "", [])]
    if not os.path.exists(path()):
        out.insert(0, f"no {path()} (run ./setup)")
    return out


def get(key, default=None):
    v = _lookup(key)
    if v in (None, "", []):
        if key in REQUIRED:
            sys.exit(f"factory.toml: {key} is not set. Run ./setup, or set it in {path()}.")
        return default
    if isinstance(v, str) and (key.startswith("paths.") and v.startswith("~")):
        v = os.path.expanduser(v)
    return v


def root():
    """The crew's folder: paths.root if set, else this pack's folder."""
    r = _lookup("paths.root")
    return os.path.abspath(os.path.expanduser(r)) if r else ROOT


def main(argv):
    if argv[:1] == ["get"] and len(argv) == 2:
        v = get(argv[1])
        if isinstance(v, list):
            print("\n".join(str(x) for x in v))
        elif v is not None:
            print(v)
        return 0
    if argv[:1] == ["check"]:
        m = missing()
        for k in m:
            print("missing:", k)
        return 1 if m else 0
    if argv[:1] == ["root"]:
        print(root())
        return 0
    sys.stderr.write(__doc__)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
