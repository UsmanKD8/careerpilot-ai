"""Ranking and extraction metrics. `ranked` is a list of job ids, best first;
`relevance` maps job id -> grade (0 = not relevant, 1 = related, 2 = target role)."""
import math


# Share of the top k results that are relevant
def precision_at_k(ranked, relevance, k):
    return sum(relevance.get(j, 0) > 0 for j in ranked[:k]) / k


# Share of all relevant jobs found in the top k
def recall_at_k(ranked, relevance, k):
    total = sum(g > 0 for g in relevance.values())
    return sum(relevance.get(j, 0) > 0 for j in ranked[:k]) / total if total else 0.0


# Score based on the position of the first relevant job
def reciprocal_rank(ranked, relevance):
    return next((1 / (i + 1) for i, j in enumerate(ranked) if relevance.get(j, 0) > 0), 0.0)


def ndcg_at_k(ranked, relevance, k):
    """Normalised Discounted Cumulative Gain with graded relevance: DCG = sum (2^rel - 1) / log2(i + 2)."""
    dcg = sum((2 ** relevance.get(j, 0) - 1) / math.log2(i + 2) for i, j in enumerate(ranked[:k]))
    ideal = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


# Compare predicted skills with the correct skills
def precision_recall_f1(predicted, gold):
    predicted, gold = set(predicted), set(gold)
    tp = len(predicted & gold)
    precision = tp / len(predicted) if predicted else (1.0 if not gold else 0.0)
    recall = tp / len(gold) if gold else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1
