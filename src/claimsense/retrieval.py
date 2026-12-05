"""Deterministic clause retrieval: BM25 over the policy corpus, keyed by clause ID (D-005, D-019).

No embeddings and no network, so retrieval behaves the same in CI, on a laptop and in the container.
Every search in a run is recorded in a RetrievalLog; the citation validator trusts only that log.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .contracts import ClauseEntry, RetrievalHit, RetrievalQuery, RetrievalResult
from .guardrails import looks_like_injection

_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and are as at be by for from has in is it of on or that the this to was were will with".split()
)
K1, B = 1.5, 0.75


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOPWORDS]


class ClauseIndex:
    """BM25 index over one corpus. Results are ordered by score, then clause ID, so ties are stable.

    Each policy form is its own collection: document frequencies and average length are computed per
    form, so adding a form never changes how another form's clauses rank.
    """

    def __init__(self, clauses: list[ClauseEntry]) -> None:
        # Keyed by form and clause ID: one clause ID can carry different wording on different policy forms,
        # as editions do. A clause planted on one form can never be retrieved for another (D-045).
        self.clauses = {(c.form_number, c.clause_id): c for c in clauses}
        self._terms = {
            (c.form_number, c.clause_id): Counter(tokenize(" ".join([c.heading, c.section, c.text, *c.tags])))
            for c in clauses
        }
        self._size: Counter[str] = Counter()
        self._total_length: Counter[str] = Counter()
        self._doc_freq: dict[str, Counter[str]] = {}
        for (form, _), terms in self._terms.items():
            self._size[form] += 1
            self._total_length[form] += sum(terms.values())
            self._doc_freq.setdefault(form, Counter()).update(terms.keys())

    @classmethod
    def from_file(cls, path: Path) -> ClauseIndex:
        records = json.loads(path.read_text(encoding="utf-8"))
        return cls([ClauseEntry.model_validate(r) for r in records])

    def _score(self, key: tuple[str, str], query_terms: list[str]) -> float:
        form = key[0]
        terms = self._terms[key]
        length = sum(terms.values())
        size, doc_freq = self._size[form], self._doc_freq[form]
        avg_length = self._total_length[form] / size
        score = 0.0
        for term in query_terms:
            freq = terms.get(term, 0)
            if not freq:
                continue
            n = doc_freq[term]
            idf = math.log(1 + (size - n + 0.5) / (n + 0.5))
            score += idf * freq * (K1 + 1) / (freq + K1 * (1 - B + B * length / avg_length))
        return score

    def search(self, query: RetrievalQuery) -> RetrievalResult:
        """Top-k clauses of one form with a positive score."""
        query_terms = tokenize(query.query)
        scored = [
            (self._score(key, query_terms), key[1])
            for key in self.clauses
            if key[0] == query.form_number
        ]
        ranked = sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1]))[: query.top_k]
        form = query.form_number
        hits = [
            RetrievalHit(clause_id=cid, score=round(score, 4), heading=self.clauses[(form, cid)].heading,
                         text=self.clauses[(form, cid)].text)
            for score, cid in ranked
        ]
        return RetrievalResult(query=query, hits=hits)


@dataclass
class RetrievalLog:
    """Every clause retrieved for one claim in one run. The citation validator's source of truth."""

    index: ClauseIndex | None
    form_number: str
    queries: list[str] = field(default_factory=list)
    hits: dict[str, RetrievalHit] = field(default_factory=dict)
    quarantined: list[str] = field(default_factory=list)

    def search(self, query: str, top_k: int) -> list[RetrievalHit]:
        """Search, quarantining any clause whose text carries instructions before a model can see it."""
        result = self.index.search(RetrievalQuery(query=query[:2000], form_number=self.form_number, top_k=top_k))
        self.queries.append(query)
        clean = []
        for hit in result.hits:
            if looks_like_injection(hit.text):
                if hit.clause_id not in self.quarantined:
                    self.quarantined.append(hit.clause_id)
                continue
            self.hits.setdefault(hit.clause_id, hit)
            clean.append(hit)
        return clean

    def record(self, query: str, hits: list[dict]) -> list[RetrievalHit]:
        """Record what the MCP door's search_clauses returned (Milestone 4). The door already ran the
        search on this claim's form and quarantined injected clause text, so this only keeps the log
        the citation validator trusts."""
        self.queries.append(query)
        recorded = []
        for hit in hits:
            entry = RetrievalHit(clause_id=hit["clause_id"], score=0.0, heading=hit["heading"], text=hit["text"])
            self.hits.setdefault(entry.clause_id, entry)
            recorded.append(entry)
        return recorded

    @property
    def retrieved_ids(self) -> list[str]:
        return list(self.hits)
