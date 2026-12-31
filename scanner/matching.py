"""Keyword matching: case-insensitive, whole word or phrase, with a check for engineering look-alikes."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

FIELDS = ("title", "description", "department", "pdf_spec")
CONTEXT_CHARS = 90


@dataclass
class Keyword:
    key: str
    label: str
    portal_query: str
    pattern: re.Pattern
    noise: re.Pattern | None = None


@dataclass
class MatchResult:
    keywords: list[str] = field(default_factory=list)
    matched_in: list[str] = field(default_factory=list)
    relevance: str = "likely"  # "likely" or "review"
    snippet: str = ""

    def __bool__(self) -> bool:
        return bool(self.keywords)


def _default_pattern(key: str) -> str:
    return r"[\s\-\u2010-\u2015]+".join(re.escape(w) for w in key.split())


class Matcher:
    def __init__(self, path: str | Path | None = None):
        raw = yaml.safe_load(Path(path or Path(__file__).with_name("keywords.yml")).read_text("utf-8"))
        self.keywords = [
            Keyword(
                key=k["key"],
                label=k.get("label", k["key"]),
                portal_query=k.get("portal_query", k["key"]),
                pattern=re.compile(
                    rf"(?<![A-Za-z0-9])(?:{k.get('pattern') or _default_pattern(k['key'])})s?(?![A-Za-z0-9])", re.I
                ),
                noise=re.compile(k["noise"], re.I) if k.get("noise") else None,
            )
            for k in raw["keywords"]
        ]
        self.security = re.compile(raw["security_context"], re.I)

    def portal_queries(self) -> dict[str, list[str]]:
        """GeM search term -> keywords it covers, so two keywords never cost two identical searches."""
        out: dict[str, list[str]] = {}
        for k in self.keywords:
            out.setdefault(k.portal_query, []).append(k.key)
        return out

    def _is_noise(self, kw: Keyword, text: str, m: re.Match) -> bool:
        if not kw.noise:
            return False
        before = text[max(0, m.start() - CONTEXT_CHARS) : m.start()]
        after = text[m.end() : m.end() + CONTEXT_CHARS]
        around = f"{before} \n {after}"
        # "AS PER PQC" needs the match itself in view
        near = text[max(0, m.start() - CONTEXT_CHARS) : m.end() + CONTEXT_CHARS]
        return bool(kw.noise.search(near)) and not self.security.search(around)

    def match(self, **fields: str | None) -> MatchResult:
        result = MatchResult()
        clean = False
        for name in FIELDS:
            text = fields.get(name) or ""
            for kw in self.keywords:
                hits = list(kw.pattern.finditer(text))
                if not hits:
                    continue
                if kw.key not in result.keywords:
                    result.keywords.append(kw.key)
                if name not in result.matched_in:
                    result.matched_in.append(name)
                good = [m for m in hits if not self._is_noise(kw, text, m)]
                if not result.snippet or (good and not clean):
                    result.snippet = _snippet(text, (good or hits)[0])
                clean = clean or bool(good)
        result.relevance = "likely" if clean else "review"
        order = [k.key for k in self.keywords]
        result.keywords.sort(key=order.index)
        return result


def _snippet(text: str, m: re.Match, pad: int = 70) -> str:
    a, b = max(0, m.start() - pad), min(len(text), m.end() + pad)
    s = re.sub(r"\s+", " ", text[a:b]).strip()
    return ("…" if a else "") + s + ("…" if b < len(text) else "")
