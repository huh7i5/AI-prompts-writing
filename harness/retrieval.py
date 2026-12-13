"""Rank candidate passages locally. Only literal, scoped comparisons are automatic."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict

_NUMBER = re.compile(r"[+−-]?\d+(?:,\d{3})*(?:\.\d+)?%?")
_TOKENS = re.compile(r"[a-z]+(?:'[a-z]+)?|[\u3400-\u9fff]+|" + _NUMBER.pattern)
_STOP = set("a an are as at be been by can did do does for from had has have he her in is it its of on or that"
            " the their these they this those to was were which who will with would and".split())


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).lower().split())


def terms(text: str) -> list[str]:
    result = []
    for word in _TOKENS.findall(normalize(text)):
        if word in _STOP:
            continue
        if "\u3400" <= word[0] <= "\u9fff":
            result.extend(word[i:i+2] for i in range(max(1, len(word)-1)))
        elif word[0].isalpha():
            if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
                word = word[:-1]
            result.append(word)
        else:
            result.append(word.replace(",", "").replace("−", "-"))
    return result


class PassageIndex:
    """Small inverted index. Keep document metadata attached to returned paragraphs."""
    def __init__(self, passages: list[dict]):
        self.passages = passages
        self.postings = defaultdict(list)
        self.words = []
        for i, passage in enumerate(passages):
            words = terms(passage["text"])
            self.words.append(words)
            for term, frequency in Counter(words).items():
                self.postings[term].append((i, frequency))
        self.average = sum(map(len, self.words)) / max(1, len(passages)) or 1

    def search(self, sentence: str, limit: int = 3) -> list[dict]:
        query = terms(sentence)
        pairs = set(zip(query, query[1:]))
        scores = Counter()
        for term in dict.fromkeys(query):
            hits = self.postings.get(term, ())
            # BM25 with a modest bonus for adjacent matched words.
            weight = math.log((len(self.passages) + 1) / (len(hits) + .5))
            for i, count in hits:
                scaled = .45 + .55 * len(self.words[i]) / self.average
                scores[i] += weight * count * 2.2 / (count + 1.2 * scaled)
        for i in scores:
            words = self.words[i]
            scores[i] += .8 * sum(pair in pairs for pair in zip(words, words[1:]))
        return [self.passages[i] for i, _ in scores.most_common(limit)]


def compare(sentence: str, passage: str) -> tuple[str, str]:
    """Literal match or a single numeric substitution in an otherwise identical statement."""
    if not passage.strip():
        return "insufficient", "缺少可核对的原文。"
    # Keep case, negation, percentages and punctuation inside the sentence intact.
    clean = lambda text: " ".join(text.split()).rstrip("。.！!？?")
    target = clean(sentence)
    statements = [clean(s) for s in re.split(r"(?<=[。！？])|(?<=[.!?])\s+|\n+", passage)]
    if len(target) < 10 or not terms(target):
        return "pending", "片段过短，需结合上下文核对。"
    match = target in statements
    conflicts = any(_NUMBER.sub("#", s) == _NUMBER.sub("#", target)
                    and len(_NUMBER.findall(s)) == 1 and s != target for s in statements)
    if match and not conflicts:
        return "supports", "整句与片段中的原句一致。请核对出处和上下文。"
    if conflicts and not match:
        return "contradicts", "同一句话中的数值或符号不同。"
    return "pending", "找到相关片段，请核对论断和适用范围。"
