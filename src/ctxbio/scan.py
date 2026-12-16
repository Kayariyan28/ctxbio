"""Science-aware wrapper around the CTXBudgeter scanner.

The generic scanner treats confidence intervals such as ``1.09 (0.97 to 1.23)``
as phone numbers and long descriptive slugs as API keys. On 400 real randomized
trial abstracts, about a quarter of those reporting a confidence interval had at
least one such false alarm, and the compiler silently withheld the record.

Before scanning, mask only spans with a strict, well-known scientific syntax:
decimal statistics, DOIs, PubMed IDs, trial registry numbers and word slugs.
Everything else, including integers, dotted phone numbers, card numbers,
emails and credentials, is scanned exactly as before.
"""

from __future__ import annotations

import re

from ctxbudgeter import ContextScanner

# A decimal number that is not part of a longer dotted sequence such as 555.123.4567.
# The Lancet journals print decimals with a middle dot (31\u00b75).
_DECIMAL = re.compile(r"(?<![\w.\u00b7])[-\u2212]?\d+[.\u00b7]\d+(?![\w.\u00b7])")
# Crossref's recommended DOI pattern, plus legacy SICI angle brackets.
_DOI = re.compile(r"(?<![\w/])10\.\d{4,9}/[-._;()/:<>A-Za-z0-9]+")
_PMID = re.compile(r"\bPMID:\s*[1-9][0-9]*\b", re.I)
_REGISTRY = re.compile(
    r"\b(?:NCT\d{8}|ISRCTN\d{8}|ACTRN\d{14}|DRKS\d{8}|EudraCT\s?\d{4}-\d{6}-\d{2}"
    r"|ChiCTR-?[A-Z]{0,3}-?\d{8,10}|CTRI/\d{4}/\d{2,3}/\d{6})\b"
)
# Lowercase word slugs such as recovery-hydroxychloroquine-28-day-mortality.
# Each segment is letters, digits, or letters followed by digits, never a random mix.
_SLUG = re.compile(r"\b[a-z]+\d*(?:[-_](?:[a-z]+\d*|\d+[a-z]*))+\b")

_SCANNER = ContextScanner()


def mask_scientific(text: str) -> str:
    """Replace strictly formatted scientific tokens with inert placeholders."""
    text = _DOI.sub("DOI", text)
    text = _PMID.sub("PMID", text)
    text = _REGISTRY.sub("REGISTRY", text)
    text = _SLUG.sub(lambda m: "slug" if len(m[0]) >= 32 else m[0], text)
    return _DECIMAL.sub("#", text)


# Detectors whose generic number or token shapes collide with scientific notation.
# All other detectors, such as provider keys, emails and private keys, see raw text.
_SHAPE_ONLY = frozenset({"phone", "credit_card", "api_key_generic"})


def findings(text: str) -> tuple[str, ...]:
    """Return scanner categories for one projected record.

    Specific credential and contact detectors run on the original text. Generic
    number and token shapes run after masking strict scientific notation.
    """
    raw = [f.category for f in _SCANNER.scan(text).findings if f.category not in _SHAPE_ONLY]
    masked = [
        f.category
        for f in _SCANNER.scan(mask_scientific(text)).findings
        if f.category in _SHAPE_ONLY
    ]
    return tuple(raw + masked)
