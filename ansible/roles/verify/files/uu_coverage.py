#!/usr/bin/python3
"""Fail when unattended-upgrades would skip a package source apt uses.

Debian's default patterns name origin=Debian, so on Raspbian they match no
source and the box never patches itself while the log reads like it does. This
asks unattended-upgrade's own matcher, loaded from its script, about each
source in apt's cache, so it judges exactly as the nightly run will.
"""
import importlib.machinery
import importlib.util
import sys

import apt_pkg

PATH = "/usr/bin/unattended-upgrade"


def load_uu():
    loader = importlib.machinery.SourceFileLoader("unattended_upgrade", PATH)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def main():
    uu = load_uu()
    apt_pkg.init()
    allowed = uu.get_allowed_origins()
    missed = sorted({
        f"o={f.origin},n={f.codename},l={f.label}"
        for f in apt_pkg.Cache(progress=None).file_list
        if f.archive != "now" and not uu.is_allowed_origin(f, allowed)
    })
    print("allowed:", allowed)
    for source in missed:
        print("not patched:", source)
    sys.exit(1 if missed else 0)


if __name__ == "__main__":
    main()
