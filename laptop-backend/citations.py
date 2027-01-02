"""Puts a sentence's [n] on the source that says it.

The small chat model often writes the right facts with the wrong number (five airline claims cited
an Instagram post that held none of them; a Spirit AeroSystems figure cited a B-52 article). After the
answer is written, each sentence's cited sources are compared with the sentence's own words and
figures; a cited source that clearly says less than another one is swapped for it. Nothing is
removed and no wording changes: a sentence nobody supports keeps the number it had."""

import re

_MARK = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_SPLIT = re.compile(r"(\n+|(?<=[.!?])\s+)")
_WORD = re.compile(r"\d[\d,.]*|[^\W\d_][\w'&-]*")
_STOP = {"that", "this", "with", "from", "have", "been", "were", "which", "their", "there", "also", "into",
         "about", "than", "more", "most", "some", "such", "other", "while", "after", "before", "over",
         "they", "them", "will", "would", "could", "should", "many", "much", "only", "when", "where",
         "what", "each", "both", "same", "because", "including", "during", "since", "until", "being"}
# A better source must beat the cited one by this much of the sentence, and hold at least this share.
MARGIN = 0.25
MIN_SUPPORT = 0.5
MIN_TOKENS = 3


def _tokens(text: str) -> set[str]:
    """The sentence's figures (commas dropped) and words of 4+ letters, a word by its first 5 letters."""
    found = set()
    for w in _WORD.findall(text.lower()):
        if w[0].isdigit():
            w = w.replace(",", "").rstrip(".")
            if w:
                found.add(w)
        elif len(w) >= 4 and w not in _STOP:
            found.add(w[:5])
    return found


def _support(claim: set[str], source: set[str]) -> float:
    return len(claim & source) / len(claim) if claim else 0.0


def repair(answer: str, sources: list[dict]) -> str:
    """`answer` with each sentence's [n] moved to the source that holds most of the sentence, when the
    cited one clearly holds much less. `sources` are the numbered results, in order."""
    if not sources or not _MARK.search(answer):
        return answer
    texts = [_tokens(f"{s.get('title', '')} {s.get('content', '')}".lower().replace(",", "")) for s in sources]
    # Figures keep their commas out of the comparison on both sides.
    parts = _SPLIT.split(answer)
    for i in range(0, len(parts), 2):
        sentence = parts[i]
        if not _MARK.search(sentence):
            continue
        claim = _tokens(_MARK.sub("", sentence).replace(",", ""))
        if len(claim) < MIN_TOKENS:
            continue
        scores = [_support(claim, t) for t in texts]
        best = max(range(len(scores)), key=lambda k: scores[k])

        def fix(match: re.Match) -> str:
            numbers = [int(n) for n in re.findall(r"\d+", match.group(1))]
            out = []
            for n in numbers:
                if 1 <= n <= len(sources) and scores[best] >= MIN_SUPPORT and scores[best] - scores[n - 1] >= MARGIN:
                    n = best + 1
                if n not in out:
                    out.append(n)
            return "[" + ", ".join(map(str, out)) + "]"

        parts[i] = _MARK.sub(fix, sentence)
    return "".join(parts)
