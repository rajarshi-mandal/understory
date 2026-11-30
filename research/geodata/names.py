from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

GENERIC_TOKENS = {"conservation", "area", "land", "lands", "the", "of", "and"}
TOKEN_SIMILARITY = 0.85


def tokens(name: str) -> list[str]:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = text.replace("'s", "s").replace("'", "")
    out = []
    for tok in re.split(r"[^a-z0-9]+", text):
        if not tok or tok in GENERIC_TOKENS:
            continue
        if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        out.append(tok)
    return out


def _same_token(a: str, b: str) -> bool:
    return a == b or SequenceMatcher(None, a, b).ratio() >= TOKEN_SIMILARITY


def match_score(query: str, candidate: str) -> float:
    q, c = tokens(query), tokens(candidate)
    if not q:
        return 0.0
    return sum(any(_same_token(t, u) for u in c) for t in q) / len(q)


def clean_site_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name).strip()
    return re.sub(r"\s+Conservation (Area|Land)$", "", name, flags=re.I)


def slugify(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = text.replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")
