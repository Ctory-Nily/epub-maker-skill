#!/usr/bin/env python3
"""epub-maker compatibility CLI entry point. Implementation lives in epubmaker/."""
from __future__ import annotations
import sys
from pathlib import Path

# A script directory is on sys.path when its wrapper is executed.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from epubmaker import common, source, render, fonts, confirm, japanese, inspect, build, verify, cleanup, cli

_MODULES = (common, source, render, fonts, confirm, japanese, inspect, build, verify, cleanup, cli,)

# Compatibility façade: existing imports (template_clone, tests, clients)
# and the original direct entry points continue to expose every old name.
for _module in _MODULES:
    for _name in dir(_module):
        if not _name.startswith("__"):
            globals()[_name] = getattr(_module, _name)
del _module, _name

if __name__ == "__main__":
    sys.exit(main())
