import math
import random

ALPHA = 0.1
MASK = {0}
TOKENS = {
    "C": [(1.0, 0.0), (0.0, 1.0)],
    "R": [(0.8, 0.2), (-0.2, 1.1)],
    "G": [(0.5, 0.7), (-0.4, 1.5)],
    "L": [(0.5, 0.7), (0.0, 1.0)],
}


def mean_diff(left, right, indices):
    rows = [
        tuple(left[j][d] - right[j][d] for d in range(2))
        for j in indices
    ]
    return tuple(sum(row[d] for row in rows) / len(rows) for d in range(2))


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb)


def residuals(tokens):
    outside = set(range(2)) - MASK
    return {
        "R": mean_diff(tokens["R"], tokens["C"], range(2)),
        "B": mean_diff(tokens["G"], tokens["L"], outside),
        "G": mean_diff(tokens["G"], tokens["R"], MASK),
        "L": mean_diff(tokens["L"], tokens["C"], MASK),
    }


def residual_loss(ds):
    global_basis = tuple((ds["R"][d] + ds["B"][d]) / 2 for d in range(2))
    local_basis = tuple((ds["G"][d] + ds["L"][d]) / 2 for d in range(2))
    return (
        1 - cosine(ds["R"], ds["B"])
        + 1 - cosine(ds["G"], ds["L"])
        + cosine(global_basis, local_basis) ** 2
    )


def projected(tokens, phi):
    return {h: [(phi * x, y) for x, y in grid] for h, grid in tokens.items()}


def softmax(logits):
    exps = [math.exp(v) for v in logits]
    total = sum(exps)
    return [v / total for v in exps]


ds = residuals(TOKENS)
margin = (
    cosine(ds["R"], ds["B"])
    + cosine(ds["G"], ds["L"])
    - cosine(ds["R"], ds["L"])
    - cosine(ds["B"], ds["G"])
) / 2
literal_l1 = residual_loss(ds)
literal_l101 = residual_loss(ds)  # z is cached/frozen, so phi is absent.
projected_l1 = residual_loss(residuals(projected(TOKENS, 1.0)))
projected_l101 = residual_loss(residuals(projected(TOKENS, 1.01)))

labels = ["C", "R", "G", "L"]
# A deliberately confusable T2 observation: all four history logits tie.
# This is the regime in which the candidate claims set-valued abstention is
# distinct from the naive four-way argmax.
q = dict(zip(labels, softmax([0.0, 0.0, 0.0, 0.0])))
pi = [0.8, 0.1]
camera_map = [q["C"] + q["L"] * (1 - p) for p in pi]
event = {
    "global": q["R"] + q["G"],
    "semantic": q["G"] + q["L"],
    "local": q["G"] + q["L"],
}
cal_scores = {
    "C": [0.10, 0.18, 0.24, 0.31, 0.39, 0.46, 0.53, 0.61, 0.72, 0.90],
    "R": [0.08, 0.15, 0.22, 0.29, 0.35, 0.41, 0.48, 0.54, 0.60, 0.90],
    "G": [0.09, 0.17, 0.25, 0.32, 0.39, 0.46, 0.52, 0.59, 0.64, 0.90],
    "L": [0.07, 0.14, 0.23, 0.30, 0.37, 0.45, 0.53, 0.60, 0.68, 0.90],
}


def conformal_threshold(scores):
    n = len(scores)
    k = math.ceil((n + 1) * (1 - ALPHA))
    return 1.0 if k > n else sorted(scores)[k - 1]


tau = {h: conformal_threshold(scores) for h, scores in cal_scores.items()}
gamma = [h for h in labels if 1 - q[h] <= tau[h]]
naive_gamma = [h for h in labels if 1 - q[h] <= tau[h]]
bad_level_n3 = math.ceil((3 + 1) * (1 - ALPHA)) / 3

random.seed(2301)
repetitions = 50000
iid_covered = 0
pooled_family_covered = 0
for _ in range(repetitions):
    iid_cal = [random.random() for _ in range(10)]
    iid_test = random.random()
    iid_covered += iid_test <= conformal_threshold(iid_cal)

    family_scores = [random.random() for _ in range(4)]
    pooled = [score for score in family_scores for _ in range(4)]
    family_test = random.random()
    pooled_family_covered += family_test <= conformal_threshold(pooled)

print("residuals", {k: tuple(round(x, 6) for x in v) for k, v in ds.items()})
print("M_cf", round(margin, 6))
print("literal_loss_phi_1.00", round(literal_l1, 9))
print("literal_loss_phi_1.01", round(literal_l101, 9))
print("literal_finite_difference", round((literal_l101 - literal_l1) / 0.01, 9))
print("projected_loss_phi_1.00", round(projected_l1, 9))
print("projected_loss_phi_1.01", round(projected_l101, 9))
print("projected_finite_difference", round((projected_l101 - projected_l1) / 0.01, 9))
print("q", {k: round(v, 6) for k, v in q.items()})
print("event", {k: round(v, 6) for k, v in event.items()})
print("camera_map", [round(v, 6) for v in camera_map])
print("tau", tau)
print("Gamma_full", gamma)
print("Gamma_naive_same_scores", naive_gamma)
print("candidate_quantile_level_n3", round(bad_level_n3, 6))
print("iid_score_coverage", round(iid_covered / repetitions, 6))
print("four_duplicates_per_family_coverage", round(pooled_family_covered / repetitions, 6))
