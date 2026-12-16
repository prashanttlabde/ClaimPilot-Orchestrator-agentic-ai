"""PII masking and server-side unmasking (engineering rule 6).

Why regex and not an LLM: masking must happen BEFORE any model sees the text, so it
has to be deterministic, free and testable. Each distinct value gets a stable token
(<PAN_1>), the token->value map stays server-side in the run state, and values are
restored only in the final customer letter. Names are not masked here (no reliable
regex); the Guard/Comms stages never invent them.
"""
from __future__ import annotations

import re

# Order matters: more specific patterns first so a PAN or phone isn't eaten as an account number.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("PAN", re.compile(r"(?<![A-Z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Z0-9])")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")),
    ("ID", re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),   # Aadhaar-like 12 digits
    ("ACCT", re.compile(r"(?<!\d)\d{9,18}(?!\d)")),                  # bank account numbers
]
_TOKEN = re.compile(r"<(?:EMAIL|PAN|PHONE|ID|ACCT)_\d+>")


class Masker:
    """Stateful so tokens stay consistent across the message and every document in one run."""

    def __init__(self, mapping: dict[str, str] | None = None):
        self.mapping: dict[str, str] = mapping if mapping is not None else {}
        self._reverse = {v: k for k, v in self.mapping.items()}
        self.counts: dict[str, int] = {}

    def mask(self, text: str) -> str:
        for kind, pat in _PATTERNS:
            def repl(m: re.Match[str], kind: str = kind) -> str:
                value = m.group(0)
                if value in self._reverse:
                    tok = self._reverse[value]
                else:
                    n = sum(1 for t in self.mapping if t.startswith(f"<{kind}_")) + 1
                    tok = f"<{kind}_{n}>"
                    self.mapping[tok], self._reverse[value] = value, tok
                self.counts[kind] = self.counts.get(kind, 0) + 1
                return tok
            text = pat.sub(repl, text)
        return text


def mask(text: str) -> tuple[str, dict[str, str]]:
    m = Masker()
    return m.mask(text), m.mapping


def unmask(text: str, mapping: dict[str, str]) -> str:
    return _TOKEN.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)


def contains_pii(text: str) -> bool:
    """True if the text still holds something maskable (used by the outbound check)."""
    return any(p.search(_TOKEN.sub("", text)) for _, p in _PATTERNS)
