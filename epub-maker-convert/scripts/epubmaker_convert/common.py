"""Convert simplified/traditional Chinese text in an EPUB without rewriting its layout.

Uses OpenCC for the character conversion. The input EPUB is opened read-only; a
 converted copy is written only when --out is supplied. Markup, CSS and images
 are carried over byte-for-byte except for changed human-facing text in
 XHTML/NCX/OPF/SVG entries. An actual conversion requires the user's original
 fonts (--fonts-dir); embedded fonts are then subset with pyftsubset to the
 characters used by the converted book.
"""

from __future__ import annotations

import argparse

import codecs

import copy

import hashlib

import html

import importlib.metadata

import json

import os

import re

import shutil

import subprocess

import sys

import tempfile

import uuid

import zipfile

from pathlib import Path, PurePosixPath

from typing import Callable, Iterable

class ConvertError(Exception):
    """A user-facing conversion error."""

def _local_name(name: str) -> str:
    return name.rsplit(":", 1)[-1].lower()

def _clean_sample(value: str) -> str:
    value = " ".join(value.split())
    if len(value) > MAX_SAMPLE_CHARS:
        return value[: MAX_SAMPLE_CHARS - 1] + "…"
    return value

def _record_change(stats: dict, kind: str, before: str, after: str) -> None:
    if len(stats["samples"]) >= MAX_SAMPLES_PER_FILE:
        return
    before = _clean_sample(before)
    after = _clean_sample(after)
    if before == after or not before:
        return
    stats["samples"].append({"kind": kind, "before": before, "after": after})

def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))

def _validate_paths(input_path: Path, output_path: Path | None) -> None:
    if not input_path.is_file():
        raise ConvertError(f"input EPUB not found: {input_path}")
    if output_path is not None:
        if _same_path(input_path, output_path):
            raise ConvertError("output path is the same as the input; choose a separate output path")
        if output_path.exists():
            raise ConvertError(
                f"output already exists: {output_path}; choose a new path (existing files are never overwritten)"
            )

TOOL_NAME = "epub-maker-convert"

REPORT_SCHEMA = 1

OPENCC_DISTRIBUTION = "opencc-python-reimplemented"

KNOWN_CONFIGS = (
    "s2t", "s2tw", "s2twp", "s2hk",
    "t2s", "tw2s", "tw2sp", "hk2s",
    "t2tw", "t2hk",
)

MARKUP_SUFFIXES = frozenset({".xhtml", ".html", ".htm", ".xht", ".ncx", ".opf", ".svg"})

FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc", ".woff", ".woff2"})

SKIP_TAGS = frozenset({"script", "style"})

VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})

TRANSLATABLE_ATTRS = frozenset({"alt", "title", "aria-label", "placeholder"})

MAX_SAMPLES_PER_FILE = 3

MAX_SAMPLE_CHARS = 120

SAMPLE_LIMIT = 5

_TOKEN_RE = re.compile(
    r"<!--.*?-->|<\?.*?\?>|<!\[CDATA\[.*?\]\]>|<![^>]*>|</?[A-Za-z_][^>]*>",
    re.DOTALL,
)

_TAG_NAME_RE = re.compile(r"^<\s*(/?)\s*([^\s/>]+)")

_ATTR_RE = re.compile(
    r"(?P<lead>\s+)(?P<name>[A-Za-z_][\w:.-]*)(?P<eq>\s*=\s*)(?P<q>[\"'])(?P<value>.*?)(?P=q)",
    re.DOTALL,
)
