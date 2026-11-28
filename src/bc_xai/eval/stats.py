"""STEP-025: Patient-clustered bootstrap, DeLong AUC test, McNemar test, and Holm-Bonferroni."""

from __future__ import annotations

import math
from typing import Callable, Sequence

import numpy as np
from scipy.stats import binomtest, chi2, norm


def clustered_bootstrap_ci(
    y_true: Sequence[int] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray,
    cluster_ids: Sequence[str],
    metric_fn: Callable[[np.ndarray, np.ndarray], float],
    n_boot: int = 5000,
    seed: int = 20261128,
    alpha: float = 0.05,
) -> dict[str, float]:
    """Resample connected patient/component clusters atomically with replacement for 95% CI."""
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(y_prob, dtype=float)
    if len(y) != len(p) or len(y) != len(cluster_ids):
        raise ValueError("Mismatched array lengths in clustered_bootstrap_ci")

    point = float(metric_fn(y, p))
    cluster_indices: dict[str, np.ndarray] = {}
    raw_buckets: dict[str, list[int]] = {}
    for i, cid in enumerate(cluster_ids):
        raw_buckets.setdefault(cid, []).append(i)
    keys = sorted(raw_buckets)
    for k in keys:
        cluster_indices[k] = np.asarray(raw_buckets[k], dtype=np.int64)

    rng = np.random.default_rng(seed)
    m = len(keys)
    stats: list[float] = []
    for _ in range(n_boot):
        drawn_clusters = rng.integers(0, m, size=m)
        idx = np.concatenate([cluster_indices[keys[c]] for c in drawn_clusters])
        yb = y[idx]
        if len(np.unique(yb)) < 2:
            continue
        val = float(metric_fn(yb, p[idx]))
        if np.isfinite(val):
            stats.append(val)

    if not stats:
        return {"point": point, "ci_low": point, "ci_high": point, "n_valid_boot": 0}
    lo = float(np.quantile(stats, alpha / 2.0))
    hi = float(np.quantile(stats, 1.0 - alpha / 2.0))
    return {"point": point, "ci_low": lo, "ci_high": hi, "n_valid_boot": len(stats)}


def _compute_midrank(x: np.ndarray) -> np.ndarray:
    order = np.argsort(x)
    sorted_x = x[order]
    n = len(x)
    midrank = np.zeros(n, dtype=np.float64)
    i = 0
    while i < n:
        j = i
        while j < n and sorted_x[j] == sorted_x[i]:
            j += 1
        val = 0.5 * (i + j - 1) + 1.0
        midrank[i:j] = val
        i = j
    out = np.empty(n, dtype=np.float64)
    out[order] = midrank
    return out


def _fast_delong(preds_sorted: np.ndarray, label_1_count: int) -> tuple[np.ndarray, np.ndarray]:
    """Sun & Xu (2014) fast DeLong covariance across stacked predictions [K, N_pos + N_neg]."""
    m = label_1_count
    n = preds_sorted.shape[1] - m
    k = preds_sorted.shape[0]
    tx = np.empty((k, m), dtype=np.float64)
    ty = np.empty((k, n), dtype=np.float64)
    tz = np.empty((k, m + n), dtype=np.float64)
    for r in range(k):
        tx[r] = _compute_midrank(preds_sorted[r, :m])
        ty[r] = _compute_midrank(preds_sorted[r, m:])
        tz[r] = _compute_midrank(preds_sorted[r, :])
    aucs = tz[:, :m].sum(axis=1) / (m * n) - float(m + 1) / (2.0 * n)
    v01 = (tz[:, :m] - tx) / n
    v10 = 1.0 - (tz[:, m:] - ty) / m
    sx = np.cov(v01) if m > 1 else np.zeros((k, k))
    sy = np.cov(v10) if n > 1 else np.zeros((k, k))
    delong_cov = sx / m + sy / n
    return aucs, delong_cov


def delong_roc_test(
    y_true: Sequence[int] | np.ndarray,
    scores_a: Sequence[float] | np.ndarray,
    scores_b: Sequence[float] | np.ndarray,
) -> dict[str, float]:
    """Two-sided paired DeLong test comparing AUROC of model A vs model B on identical subjects."""
    y = np.asarray(y_true, dtype=int)
    a = np.asarray(scores_a, dtype=np.float64)
    b = np.asarray(scores_b, dtype=np.float64)
    if y.shape != a.shape or y.shape != b.shape:
        raise ValueError("y_true, scores_a, and scores_b must have identical 1D shapes.")
    pos_mask = y == 1
    m = int(np.sum(pos_mask))
    n = len(y) - m
    if m == 0 or n == 0:
        raise ValueError("DeLong test requires both positive and negative ground-truth cases.")

    stacked = np.vstack([np.concatenate([a[pos_mask], a[~pos_mask]]), np.concatenate([b[pos_mask], b[~pos_mask]])])
    aucs, cov = _fast_delong(stacked, label_1_count=m)
    auc_a, auc_b = float(aucs[0]), float(aucs[1])
    delta = auc_a - auc_b
    var_diff = float(cov[0, 0] + cov[1, 1] - 2.0 * cov[0, 1])
    if var_diff <= 1e-16:
        z = 0.0
        p_val = 1.0
    else:
        z = delta / math.sqrt(var_diff)
        p_val = float(2.0 * norm.sf(abs(z)))
    return {
        "auc_a": auc_a,
        "auc_b": auc_b,
        "delta_auc": delta,
        "se_diff": math.sqrt(max(var_diff, 0.0)),
        "z_stat": float(z),
        "p_value": p_val,
    }


def mcnemar_paired_test(
    y_true: Sequence[int] | np.ndarray,
    pred_a: Sequence[int] | np.ndarray,
    pred_b: Sequence[int] | np.ndarray,
) -> dict[str, float | int | str]:
    """Exact binomial / continuity-corrected McNemar test on paired binary predictions."""
    y = np.asarray(y_true, dtype=int)
    ca = np.asarray(pred_a, dtype=int) == y
    cb = np.asarray(pred_b, dtype=int) == y
    n01 = int(np.sum(ca & (~cb)))  # A right, B wrong
    n10 = int(np.sum((~ca) & cb))  # A wrong, B right
    disc = n01 + n10
    if disc == 0:
        return {"n01": 0, "n10": 0, "statistic": 0.0, "p_value": 1.0, "method": "exact_binomial"}
    if disc < 25:
        res = binomtest(k=min(n01, n10), n=disc, p=0.5, alternative="two-sided")
        return {"n01": n01, "n10": n10, "statistic": float(min(n01, n10)), "p_value": float(res.pvalue), "method": "exact_binomial"}
    stat = float(((abs(n01 - n10) - 1.0) ** 2) / disc)
    p_val = float(chi2.sf(stat, df=1))
    return {"n01": n01, "n10": n10, "statistic": stat, "p_value": p_val, "method": "continuity_chi2"}


def holm_bonferroni_adjust(p_values: Sequence[float]) -> list[float]:
    """Holm-Bonferroni step-down family-wise error adjusted p-values."""
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(float(p) for p in p_values), key=lambda pair: pair[1])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p_val) in enumerate(indexed):
        mult = m - rank
        val = min(1.0, p_val * mult)
        running_max = max(running_max, val)
        adjusted[orig_idx] = running_max
    return adjusted
