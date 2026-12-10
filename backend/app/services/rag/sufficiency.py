from dataclasses import dataclass
import re

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can", "could",
    "did", "do", "does", "for", "from", "had", "has", "have", "how", "i", "in", "is",
    "it", "its", "last", "latest", "me", "my", "of", "on", "or", "our", "recent",
    "report", "reports", "result", "results", "show", "tell", "that", "the", "their",
    "them", "these", "this", "to", "was", "were", "what", "when", "where", "which",
    "who", "why", "will", "with", "would", "you", "your",
}


@dataclass
class EvidenceCoverage:
    ratio: float
    weak: bool
    missing_terms: list[str]
    matched_terms: list[str]


def _content_tokens(text: str) -> list[str]:
    norm = re.sub(r"[^a-z0-9]+", " ", text.lower())
    seen: list[str] = []
    for tok in norm.split():
        if len(tok) >= 2 and tok not in _STOPWORDS and tok not in seen:
            seen.append(tok)
    return seen


def measure_evidence_coverage(question: str, chunk_texts: list[str]) -> EvidenceCoverage:
    """
    Measure what fraction of the question's content terms appear in the retrieved set.
    Used to warn when retrieval may be off-corpus or missing key concepts.
    """
    q_terms = _content_tokens(question)
    if not q_terms:
        return EvidenceCoverage(ratio=1.0, weak=False, missing_terms=[], matched_terms=[])

    corpus_norm = " ".join(re.sub(r"[^a-z0-9]+", " ", t.lower()) for t in chunk_texts)
    corpus_tokens = set(corpus_norm.split())

    matched: list[str] = []
    missing: list[str] = []
    for term in q_terms:
        if term in corpus_tokens or any(tok.startswith(term) or term.startswith(tok) for tok in corpus_tokens if len(tok) >= 4 and len(term) >= 4):
            matched.append(term)
        else:
            missing.append(term)

    ratio = round(len(matched) / len(q_terms), 3)
    weak = ratio < 0.5 and len(missing) >= 1
    return EvidenceCoverage(
        ratio=ratio,
        weak=weak,
        missing_terms=missing,
        matched_terms=matched,
    )
