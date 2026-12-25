"""The BM25 formula of the `rank_bm25` package (BM25Okapi, its default settings), in NumPy.

It differs from Lucene in one way that matters. A word in more than half of all passages gets
a negative weight, which the package replaces with 0.25 x the average weight. Most words are
rare, so that average is high, and "the" ends up counting for a lot instead of for nothing.

Written here, not imported, because the package holds every passage's word counts in Python
dicts and would not fit 2.4M passages in memory. Only postings for words in the queries are kept.
"""

from __future__ import annotations

from array import array
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable

import numpy as np

K1, B, EPSILON = 1.5, 0.75, 0.25

Tokenizer = Callable[[str], list[str]]


def top_k(
    passages: Iterable[tuple[str, str]],
    queries: list[str],
    tokenize: Tokenizer,
    k: int,
    epsilon: float = EPSILON,
) -> list[list[tuple[str, float]]]:
    """The k best (passage ID, score) pairs for each query, ties by passage ID.

    `epsilon=0` removes the quirk: very common words then count for nothing.
    """
    query_words = [tokenize(q) for q in queries]
    wanted = {w for words in query_words for w in words}
    ids: list[str] = []
    lengths = array("i")
    document_frequency: Counter[str] = Counter()
    where: dict[str, array[int]] = defaultdict(lambda: array("i"))
    how_often: dict[str, array[int]] = defaultdict(lambda: array("i"))
    for i, (passage_id, text) in enumerate(passages):
        counts = Counter(tokenize(text))
        ids.append(passage_id)
        lengths.append(counts.total())
        document_frequency.update(counts.keys())
        for word in counts.keys() & wanted:
            where[word].append(i)
            how_often[word].append(counts[word])

    n = len(ids)
    df = np.fromiter(document_frequency.values(), dtype=float, count=len(document_frequency))
    all_idf = np.log(n - df + 0.5) - np.log(df + 0.5)
    idf = dict(zip(document_frequency, all_idf.tolist(), strict=True))
    floor = epsilon * float(all_idf.mean())

    length = np.array(lengths, dtype=float)
    norm = K1 * (1 - B + B * length / length.mean())
    results = []
    for words in query_words:
        scores = np.zeros(n)
        # A word repeated in the query counts each time, as in the package.
        for word, times in Counter(words).items():
            if word not in where:
                continue
            docs = np.frombuffer(where[word], dtype=np.int32)
            tf = np.frombuffer(how_often[word], dtype=np.int32).astype(float)
            weight = idf[word] if idf[word] >= 0 else floor
            scores[docs] += times * weight * tf * (K1 + 1) / (tf + norm[docs])
        cut = np.partition(scores, -k)[-k] if n > k else -np.inf
        best = [(ids[i], float(scores[i])) for i in np.flatnonzero(scores >= cut) if scores[i] > 0]
        results.append(sorted(best, key=lambda hit: (-hit[1], hit[0]))[:k])
    return results
