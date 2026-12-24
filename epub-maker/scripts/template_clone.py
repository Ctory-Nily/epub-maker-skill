#!/usr/bin/env python3
"""Compatibility entry point for template_clone; implementation lives in epubmaker/template.py."""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from epubmaker.template import *  # noqa: F401,F403 -- preserve the old module's public names

if __name__ == "__main__":
    sys.exit(main())
