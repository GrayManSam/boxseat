"""Mask secrets before anything reaches the screen, so Boxseat is safe to leave on a shared screen or stream.

Redaction is best effort: it catches the common shapes of keys, tokens and passwords.
It is not a guarantee, and the README says so.
"""
from __future__ import annotations

import os
import re

MASK = "•••"

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Private key blocks
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S), "[private key " + MASK + "]"),
    # Well-known token prefixes
    (re.compile(r"\b(sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{12,})"), MASK),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"), MASK),
    (re.compile(r"\b(xox[abposr]-[A-Za-z0-9\-]{10,})"), MASK),
    (re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"), MASK),
    (re.compile(r"\b(AIza[0-9A-Za-z_\-]{30,})"), MASK),
    (re.compile(r"\b((?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{10,})"), MASK),
    (re.compile(r"\bglpat-[A-Za-z0-9_\-]{16,}"), MASK),
    (re.compile(r"\bnpm_[A-Za-z0-9]{30,}"), MASK),
    # JWTs
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), MASK),
    # Authorization headers
    (re.compile(r"(?i)\b(authorization:\s*(?:bearer|basic|token)\s+)\S+"), r"\1" + MASK),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._\-+/=]{12,}"), r"\1" + MASK),
    # key=value and key: value for secret-looking keys
    (re.compile(r"(?i)\b([A-Z0-9_]*(?:pass(?:word|wd)?|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|credential|auth)[A-Z0-9_]*)"
                r"(\s*[=:]\s*)(['\"]?)[^\s'\"&;,]{3,}\3"), r"\1\2\3" + MASK + r"\3"),
    # --password x, -p x style flags
    (re.compile(r"(?i)(--?(?:password|passwd|token|secret|api-key|apikey)(?:=|\s+))(['\"]?)[^\s'\"]+\2"), r"\1\2" + MASK + r"\2"),
    # user:password@host in URLs
    (re.compile(r"(\b[a-z][a-z0-9+.\-]*://[^/\s:@]+:)[^@\s/]+@"), r"\1" + MASK + "@"),
    # Long hex/base64 blobs that look like secrets (40+ chars, mixed)
    (re.compile(r"\b(?=[A-Za-z0-9+/_\-]*[0-9])(?=[A-Za-z0-9+/_\-]*[A-Za-z])[A-Za-z0-9+/_\-]{48,}={0,2}"), MASK),
]

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_MAC = re.compile(r"\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b")


class Redactor:
    """Masks secrets. Optionally also e-mail addresses, IP and MAC addresses (``--private``)."""

    def __init__(self, private: bool = False, home: str | None = None) -> None:
        self.private = private
        self.home = home if home is not None else os.path.expanduser("~")

    def __call__(self, text: str) -> str:
        if not text:
            return text
        for pat, repl in _PATTERNS:
            text = pat.sub(repl, text)
        if self.private:
            text = _EMAIL.sub("[email]", text)
            text = _IPV4.sub("[ip]", text)
            text = _MAC.sub("[mac]", text)
        if self.home and len(self.home) > 1:
            text = text.replace(self.home, "~")
        return text
