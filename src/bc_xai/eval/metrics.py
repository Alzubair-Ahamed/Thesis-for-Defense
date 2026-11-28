"""STEP-025: Classification metrics (RF09 + Q1), calibration, ROI XAI localization, and map similarity."""

from __future__ import annotations

import math
from typing import Any, Sequence

import cv2
import numpy as np
from scipy.optimize import minimize
from scipy.ndimage import distance_transform_edt
from scipy.stats import spearmanr
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve


def select_youden_threshold(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    """Select decision threshold strictly on validation set maximizing Youden's J."""
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(y_prob, dtype=float)
    fpr, tpr, thresholds = roc_curve(y, p)
    finite = np.isfinite(thresholds)
    j_scores = tpr[finite] - fpr[finite]
    best_idx = int(np.argmax(j_scores))
    return float(thresholds[finite][best_idx])


def select_sensitivity_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    min_sensitivity: float = 0.95,
) -> float:
    """Select highest threshold achieving at least target sensitivity on validation data."""
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(y_prob, dtype=float)
    _, tpr, thresholds = roc_curve(y, p)
    valid = np.where((tpr >= min_sensitivity) & np.isfinite(thresholds))[0]
    if len(valid) == 0:
        return 0.0
    return float(thresholds[int(valid[-1])])


def _specificity_at_sensitivity(y: np.ndarray, p: np.ndarray, min_sens: float) -> float:
    fpr, tpr, _ = roc_curve(y, p)
    mask = tpr >= min_sens
    if not np.any(mask):
        return 0.0
    idx = int(np.argmax(1.0 - fpr[mask]))
    return float((1.0 - fpr[mask])[idx])


def _sensitivity_at_specificity(y: np.ndarray, p: np.ndarray, min_spec: float) -> float:
    fpr, tpr, _ = roc_curve(y, p)
    spec = 1.0 - fpr
    mask = spec >= min_spec
    if not np.any(mask):
        return 0.0
    return float(np.max(tpr[mask]))


def compute_classification_metrics(
    y_true: Sequence[int] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray,
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Compute all 6 mandatory RF09 metrics plus Q1 medical-AI extensions with zero-denom guards."""
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(y_prob, dtype=float)
    if y.shape != p.shape or y.ndim != 1 or len(y) == 0:
        raise ValueError(f"Expected non-empty matching 1D arrays, got y={y.shape}, p={p.shape}")

    pred = (p >= threshold).astype(int)
    tp = int(np.sum((pred == 1) & (y == 1)))
    fp = int(np.sum((pred == 1) & (y == 0)))
    fn = int(np.sum((pred == 0) & (y == 1)))
    tn = int(np.sum((pred == 0) & (y == 0)))
    n_total = len(y)

    acc = float((tp + tn) / n_total)
    prec = float(tp / (tp + fp)) if (tp + fp) > 0 else None
    rec = float(tp / (tp + fn)) if (tp + fn) > 0 else None
    spec = float(tn / (tn + fp)) if (tn + fp) > 0 else None
    if prec is not None and rec is not None and (prec + rec) > 0.0:
        f1 = float(2.0 * prec * rec / (prec + rec))
    elif (tp + fp) == 0 or (tp + fn) == 0:
        f1 = None
    else:
        f1 = 0.0

    bal_acc = float(0.5 * ((rec or 0.0) + (spec or 0.0))) if (rec is not None and spec is not None) else None
    mcc_denom = math.sqrt(float((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn)))
    mcc = float((tp * tn - fp * fn) / mcc_denom) if mcc_denom > 0.0 else 0.0

    both_classes = len(np.unique(y)) == 2
    auroc = float(roc_auc_score(y, p)) if both_classes else None
    pr_auc = float(average_precision_score(y, p)) if both_classes else None

    return {
        "threshold": float(threshold),
        "n_total": n_total,
        "n_pos": int(np.sum(y == 1)),
        "n_neg": int(np.sum(y == 0)),
        "prevalence": float(np.mean(y)),
        "accuracy": acc,
        "precision": prec,
        "recall": rec,
        "sensitivity": rec,
        "specificity": spec,
        "f1": f1,
        "balanced_accuracy": bal_acc,
        "mcc": mcc,
        "auroc": auroc,
        "pr_auc": pr_auc,
        "spec_at_sens_90": _specificity_at_sensitivity(y, p, 0.90) if both_classes else None,
        "spec_at_sens_95": _specificity_at_sensitivity(y, p, 0.95) if both_classes else None,
        "sens_at_spec_90": _sensitivity_at_specificity(y, p, 0.90) if both_classes else None,
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }


def aggregate_component_predictions(
    component_ids: Sequence[str],
    y_true: Sequence[int] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray,
    agg_mode: str = "mean",
) -> tuple[list[str], np.ndarray, np.ndarray]:
    """Aggregate view/side probabilities cleanly to patient connected-component granularity."""
    buckets: dict[str, tuple[list[int], list[float]]] = {}
    for cid, yt, yp in zip(component_ids, y_true, y_prob):
        ys_c, ps_c = buckets.setdefault(cid, ([], []))
        ys_c.append(int(yt))
        ps_c.append(float(yp))

    out_ids: list[str] = []
    out_y: list[int] = []
    out_p: list[float] = []
    for cid in sorted(buckets):
        ys_c, ps_c = buckets[cid]
        out_ids.append(cid)
        # Malignant-dominant patient label rule matches DEC0008.
        out_y.append(1 if any(v == 1 for v in ys_c) else 0)
        out_p.append(float(np.max(ps_c) if agg_mode == "max" else np.mean(ps_c)))
    return out_ids, np.asarray(out_y, dtype=int), np.asarray(out_p, dtype=float)


def compute_ece_and_brier(
    y_true: Sequence[int] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray,
    n_bins: int = 15,
) -> dict[str, Any]:
    """Compute equal-width Expected Calibration Error (ECE), Brier score, and reliability bins."""
    y = np.asarray(y_true, dtype=float)
    p = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    brier = float(np.mean(np.square(p - y)))

    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins: list[dict[str, Any]] = []
    n = float(len(y))
    for i in range(n_bins):
        lo, hi = float(edges[i]), float(edges[i + 1])
        mask = (p >= lo) & (p <= hi if i == n_bins - 1 else p < hi)
        cnt = int(np.sum(mask))
        if cnt > 0:
            acc_bin = float(np.mean(y[mask]))
            conf_bin = float(np.mean(p[mask]))
            ece += (cnt / n) * abs(acc_bin - conf_bin)
        else:
            acc_bin = None
            conf_bin = None
        bins.append({"bin_idx": i, "low": lo, "high": hi, "count": cnt, "acc": acc_bin, "conf": conf_bin})
    return {"ece": float(ece), "brier": brier, "n_bins": n_bins, "bins": bins}


def fit_temperature_scaler(
    val_logits: Sequence[float] | np.ndarray,
    val_y_true: Sequence[int] | np.ndarray,
) -> float:
    """Fit positive scalar Temperature T > 0 strictly on validation logits via NLL."""
    z = np.asarray(val_logits, dtype=np.float64)
    y = np.asarray(val_y_true, dtype=np.float64)

    def _nll(log_t: np.ndarray) -> float:
        temp = float(np.exp(np.clip(log_t[0], -5.0, 5.0)))
        scaled = np.clip(z / temp, -50.0, 50.0)
        loss = np.logaddexp(0.0, scaled) - y * scaled
        return float(np.mean(loss))

    res = minimize(_nll, x0=np.array([0.0]), method="BFGS")
    return float(np.exp(np.clip(res.x[0], -5.0, 5.0)))


def apply_temperature_scaling(logits: Sequence[float] | np.ndarray, temperature: float) -> np.ndarray:
    """Apply frozen scalar temperature scaling and return calibrated probabilities."""
    if temperature <= 0.0:
        raise ValueError(f"Temperature must be positive, got {temperature}")
    z = np.clip(np.asarray(logits, dtype=np.float64) / float(temperature), -50.0, 50.0)
    return 1.0 / (1.0 + np.exp(-z))


def compute_roi_localization_metrics(
    raw_pos_map: np.ndarray,
    roi_mask: np.ndarray,
    breast_mask: np.ndarray | None = None,
    tolerance_px: int = 15,
) -> dict[str, Any]:
    """Compute Pointing Game, Delta-PG, EBPG, and top-k/0.50 IoU/Dice enforcing Collapsed_ZeroMap rule."""
    m_pos = np.maximum(np.asarray(raw_pos_map, dtype=np.float64), 0.0)
    roi = np.asarray(roi_mask > 0, dtype=bool)
    if m_pos.shape != roi.shape:
        raise ValueError(f"Heatmap shape {m_pos.shape} != ROI mask shape {roi.shape}")
    roi_area = int(np.sum(roi))
    if roi_area <= 0:
        raise ValueError("ROI localization metrics require a non-empty ground-truth mask.")

    fg_area = int(np.sum(breast_mask > 0)) if breast_mask is not None else int(m_pos.size)
    fg_area = max(fg_area, roi_area)
    chance_frac = float(roi_area) / float(fg_area)

    span = float(m_pos.max() - m_pos.min())
    if span <= 1e-8 or float(m_pos.sum()) <= 1e-12:
        return {
            "collapsed_zero_map": True,
            "pointing_game_0px": 0,
            "pointing_game_tol": 0,
            "delta_pg": 0.0 - chance_frac,
            "ebpg": 0.0,
            "iou_top10": 0.0,
            "dice_top10": 0.0,
            "iou_top20": 0.0,
            "dice_top20": 0.0,
            "iou_050": 0.0,
            "dice_050": 0.0,
        }

    py, px = np.unravel_index(int(np.argmax(m_pos)), m_pos.shape)
    pg_0 = int(roi[py, px])
    if pg_0 == 1:
        pg_tol = 1
    else:
        dist = distance_transform_edt(~roi)
        pg_tol = int(float(dist[py, px]) <= float(tolerance_px))

    ebpg = float(np.sum(m_pos[roi]) / np.sum(m_pos))
    norm_m = (m_pos - float(m_pos.min())) / span

    def _iou_dice(mask_pred: np.ndarray) -> tuple[float, float]:
        inter = int(np.sum(mask_pred & roi))
        pred_sum = int(np.sum(mask_pred))
        union = int(np.sum(mask_pred | roi))
        iou = float(inter / union) if union > 0 else 0.0
        dice = float(2.0 * inter / (pred_sum + roi_area)) if (pred_sum + roi_area) > 0 else 0.0
        return iou, dice

    t10 = norm_m >= np.quantile(norm_m, 0.90)
    t20 = norm_m >= np.quantile(norm_m, 0.80)
    t050 = norm_m >= 0.50
    iou10, dice10 = _iou_dice(t10)
    iou20, dice20 = _iou_dice(t20)
    iou50, dice50 = _iou_dice(t050)

    return {
        "collapsed_zero_map": False,
        "pointing_game_0px": pg_0,
        "pointing_game_tol": pg_tol,
        "delta_pg": float(pg_0) - chance_frac,
        "ebpg": ebpg,
        "iou_top10": iou10,
        "dice_top10": dice10,
        "iou_top20": iou20,
        "dice_top20": dice20,
        "iou_050": iou50,
        "dice_050": dice50,
    }


def compute_map_similarity(map_a: np.ndarray, map_b: np.ndarray) -> dict[str, float]:
    """Compute Spearman rank correlation, SSIM, and gradient-orientation cosine for XAI sanity/stability."""
    a = np.asarray(map_a, dtype=np.float64)
    b = np.asarray(map_b, dtype=np.float64)
    if a.shape != b.shape:
        raise ValueError(f"Map shapes do not match: {a.shape} vs {b.shape}")

    def _minmax(arr: np.ndarray) -> np.ndarray:
        span = float(arr.max() - arr.min())
        return (arr - float(arr.min())) / span if span > 1e-12 else np.zeros_like(arr)

    na, nb = _minmax(a), _minmax(b)
    if float(na.std()) <= 1e-12 or float(nb.std()) <= 1e-12:
        rho = 0.0
    else:
        r_val, _ = spearmanr(na.ravel(), nb.ravel())
        rho = float(r_val) if np.isfinite(r_val) else 0.0

    # Windowed structural similarity (Wang et al. 11x11 Gaussian sigma=1.5)
    c1, c2 = 0.01**2, 0.03**2
    mu_a = cv2.GaussianBlur(na.astype(np.float32), (11, 11), 1.5).astype(np.float64)
    mu_b = cv2.GaussianBlur(nb.astype(np.float32), (11, 11), 1.5).astype(np.float64)
    sig_a = cv2.GaussianBlur((na * na).astype(np.float32), (11, 11), 1.5).astype(np.float64) - mu_a * mu_a
    sig_b = cv2.GaussianBlur((nb * nb).astype(np.float32), (11, 11), 1.5).astype(np.float64) - mu_b * mu_b
    sig_ab = cv2.GaussianBlur((na * nb).astype(np.float32), (11, 11), 1.5).astype(np.float64) - mu_a * mu_b
    ssim_map = ((2 * mu_a * mu_b + c1) * (2 * sig_ab + c2)) / ((mu_a**2 + mu_b**2 + c1) * (sig_a + sig_b + c2))
    ssim_val = float(np.mean(ssim_map))

    # HOG gradient-vector cosine similarity
    gx_a = cv2.Sobel(na.astype(np.float32), cv2.CV_64F, 1, 0, ksize=3)
    gy_a = cv2.Sobel(na.astype(np.float32), cv2.CV_64F, 0, 1, ksize=3)
    gx_b = cv2.Sobel(nb.astype(np.float32), cv2.CV_64F, 1, 0, ksize=3)
    gy_b = cv2.Sobel(nb.astype(np.float32), cv2.CV_64F, 0, 1, ksize=3)
    va = np.concatenate([gx_a.ravel(), gy_a.ravel()])
    vb = np.concatenate([gx_b.ravel(), gy_b.ravel()])
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    hog_cos = float(np.dot(va, vb) / denom) if denom > 1e-12 else 0.0

    return {"spearman_rho": rho, "ssim": ssim_val, "hog_cosine": hog_cos}
