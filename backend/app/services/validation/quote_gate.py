from dataclasses import dataclass
import re
import unicodedata


@dataclass
class QuoteCheck:
    verdict: str  # 'exact' | 'fuzzy' | 'not_found'
    missing_numbers: list[str]
    passed: bool


def normalize_text(s: str) -> str:
    """NFKC normalize, casefold, keep letters, digits, and . < > % / -."""
    norm = unicodedata.normalize("NFKC", s).lower()
    norm = re.sub(r"[^\w.<>%/-]+", " ", norm, flags=re.UNICODE)
    norm = re.sub(r"\s+", " ", norm).strip()
    return norm


def _strip_edge_punctuation(token: str) -> str:
    return re.sub(r"^[.,;:]+|[.,;:]+$", "", token)


def tokenize(s: str) -> list[str]:
    norm = normalize_text(s)
    if not norm:
        return []
    return [t for t in (_strip_edge_punctuation(tok) for tok in norm.split(" ")) if t]


def numeric_tokens(s: str) -> list[str]:
    """Extract numeric tokens including decimals and censored bounds like '<0.01'."""
    return [m.group(0).replace(" ", "") for m in re.finditer(r"[<>≤≥]?\s*\d+(?:\.\d+)?", s)]


def _index_of_subarray(haystack: list[str], needle: list[str]) -> int:
    if not needle or len(needle) > len(haystack):
        return -1
    n_len = len(needle)
    for i in range(len(haystack) - n_len + 1):
        if haystack[i : i + n_len] == needle:
            return i
    return -1


def _is_bounded_subsequence(haystack: list[str], needle: list[str], max_gap: int = 3) -> bool:
    hi = 0
    for ni, n_tok in enumerate(needle):
        gap = 0
        found = False
        while hi < len(haystack):
            if haystack[hi] == n_tok:
                hi += 1
                found = True
                break
            hi += 1
            if ni > 0:
                gap += 1
                if gap > max_gap:
                    return False
        if not found:
            return False
    return True


def check_quote(quote: str, sources: list[str | None]) -> QuoteCheck:
    """
    Deterministic anti-hallucination Quote Gate.
    Verifies that the claimed verbatim quote and every numeric token inside it
    literally appear in the source page text(s).
    """
    q_tokens = tokenize(quote)
    q_numbers = numeric_tokens(quote)

    if not q_tokens or (len(q_tokens) < 2 and not q_numbers):
        return QuoteCheck(verdict="not_found", missing_numbers=q_numbers, passed=False)

    texts = [t for t in sources if isinstance(t, str) and t.strip()]
    if not texts:
        return QuoteCheck(verdict="not_found", missing_numbers=q_numbers, passed=False)

    best = "not_found"
    for text in texts:
        h_tokens = tokenize(text)
        if _index_of_subarray(h_tokens, q_tokens) >= 0:
            best = "exact"
            break
        if _is_bounded_subsequence(h_tokens, q_tokens):
            best = "fuzzy"

    collapsed_sources = [normalize_text(t).replace(" ", "") for t in texts]
    missing_numbers = [
        num for num in q_numbers if not any(num.lower() in src for src in collapsed_sources)
    ]

    needs_exact = len(q_tokens) < 3 and not q_numbers
    verdict_ok = best == "exact" if needs_exact else best != "not_found"

    return QuoteCheck(
        verdict=best,
        missing_numbers=missing_numbers,
        passed=verdict_ok and not missing_numbers,
    )
