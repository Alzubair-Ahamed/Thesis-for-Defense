"""Analytical known-answer unit tests for RF09/Q1 metrics, calibration, XAI localization, and stats."""

from __future__ import annotations

import math

import numpy as np
import pytest

from bc_xai.eval.metrics import (
    aggregate_component_predictions,
    apply_temperature_scaling,
    compute_classification_metrics,
    compute_ece_and_brier,
    compute_map_similarity,
    compute_roi_localization_metrics,
    fit_temperature_scaler,
)
from bc_xai.eval.stats import (
    clustered_bootstrap_ci,
    delong_roc_test,
    holm_bonferroni_adjust,
    mcnemar_paired_test,
)


def test_classification_metrics_perfect_inverted_and_zero_denominator() -> None:
    y = np.array([1, 1, 0, 0])
    perf = compute_classification_metrics(y, np.array([0.9, 0.8, 0.1, 0.2]), threshold=0.5)
    assert perf["accuracy"] == pytest.approx(1.0)
    assert perf["precision"] == pytest.approx(1.0)
    assert perf["recall"] == pytest.approx(1.0)
    assert perf["specificity"] == pytest.approx(1.0)
    assert perf["f1"] == pytest.approx(1.0)
    assert perf["mcc"] == pytest.approx(1.0)
    assert perf["auroc"] == pytest.approx(1.0)
    assert perf["pr_auc"] == pytest.approx(1.0)
    assert perf["confusion_matrix"] == {"tp": 2, "fp": 0, "fn": 0, "tn": 2}

    inv = compute_classification_metrics(y, np.array([0.1, 0.2, 0.9, 0.8]), threshold=0.5)
    assert inv["auroc"] == pytest.approx(0.0)
    assert inv["mcc"] == pytest.approx(-1.0)

    # All predictions negative -> TP+FP == 0 must yield None Precision/F1 rather than ZeroDivisionError.
    zero_pos = compute_classification_metrics(y, np.array([0.1, 0.2, 0.3, 0.4]), threshold=0.9)
    assert zero_pos["precision"] is None
    assert zero_pos["f1"] is None
    assert zero_pos["specificity"] == pytest.approx(1.0)


def test_component_aggregation_and_temperature_calibration() -> None:
    cids = ["COMP1", "COMP1", "COMP2", "COMP2"]
    ys = [0, 1, 0, 0]  # COMP1 contains a positive lesion view -> malignant-dominant
    ps = [0.2, 0.8, 0.1, 0.3]
    out_c, out_y, out_p = aggregate_component_predictions(cids, ys, ps, agg_mode="mean")
    assert out_c == ["COMP1", "COMP2"]
    assert out_y.tolist() == [1, 0]
    assert out_p.tolist() == pytest.approx([0.5, 0.2])

    # Overconfident logits (scale x5 vs true generative log-odds) -> Temperature scaling lowers ECE & Brier cleanly.
    rng = np.random.default_rng(7)
    z_true = np.linspace(-3.0, 3.0, 400)
    y_cal = rng.binomial(1, 1.0 / (1.0 + np.exp(-z_true)))
    z_overconf = z_true * 5.0
    p_raw = 1.0 / (1.0 + np.exp(-z_overconf))
    raw_cal = compute_ece_and_brier(y_cal, p_raw, n_bins=10)
    temp = fit_temperature_scaler(z_overconf, y_cal)
    p_scaled = apply_temperature_scaling(z_overconf, temp)
    post_cal = compute_ece_and_brier(y_cal, p_scaled, n_bins=10)
    assert temp > 2.5
    assert post_cal["brier"] < raw_cal["brier"]
    assert post_cal["ece"] < raw_cal["ece"]


def test_roi_localization_exact_and_collapsed_zero_map() -> None:
    roi = np.zeros((10, 10), dtype=np.uint8)
    roi[2:4, 2:4] = 1  # 4 pixels out of 100 foreground -> chance_frac = 0.04
    fg = np.ones((10, 10), dtype=np.uint8)

    # Energy map puts 3 units inside ROI and 1 unit outside -> EBPG = 0.75, PG = 1, Delta-PG = 0.96.
    attr = np.zeros((10, 10), dtype=np.float32)
    attr[2, 2] = 3.0
    attr[8, 8] = 1.0
    loc = compute_roi_localization_metrics(attr, roi, breast_mask=fg)
    assert loc["collapsed_zero_map"] is False
    assert loc["pointing_game_0px"] == 1
    assert loc["delta_pg"] == pytest.approx(0.96)
    assert loc["ebpg"] == pytest.approx(0.75)

    # Collapsed map rule (XAIP0001 §4): must zero PG, EBPG, IoU, Dice cleanly.
    zero_loc = compute_roi_localization_metrics(np.zeros((10, 10), dtype=np.float32), roi, breast_mask=fg)
    assert zero_loc["collapsed_zero_map"] is True
    assert zero_loc["pointing_game_0px"] == 0
    assert zero_loc["ebpg"] == 0.0
    assert zero_loc["iou_top20"] == 0.0

    # Map similarity sanity
    sim_same = compute_map_similarity(attr, attr)
    assert sim_same["spearman_rho"] == pytest.approx(1.0)
    assert sim_same["ssim"] == pytest.approx(1.0, abs=1e-4)


def test_delong_mcnemar_holm_and_clustered_bootstrap() -> None:
    y = np.array([0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1])
    s_good = np.array([0.05, 0.1, 0.15, 0.2, 0.25, 0.35, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95])
    s_weak = np.array([0.4, 0.6, 0.3, 0.7, 0.2, 0.5, 0.45, 0.55, 0.35, 0.65, 0.5, 0.6])

    dl_self = delong_roc_test(y, s_good, s_good)
    assert dl_self["delta_auc"] == pytest.approx(0.0)
    assert dl_self["p_value"] == pytest.approx(1.0)

    dl_diff = delong_roc_test(y, s_good, s_weak)
    assert dl_diff["auc_a"] == pytest.approx(1.0)
    assert dl_diff["auc_b"] < 0.75
    assert dl_diff["p_value"] < 0.05

    # Exact McNemar binomial with n01=10, n10=0 -> p = 2 * (0.5^10) = 1/512
    y_m = np.ones(12, dtype=int)
    pa = np.ones(12, dtype=int)
    pb = np.array([1, 1] + [0] * 10, dtype=int)
    mc = mcnemar_paired_test(y_m, pa, pb)
    assert mc["method"] == "exact_binomial"
    assert mc["n01"] == 10 and mc["n10"] == 0
    assert mc["p_value"] == pytest.approx(2.0 * (0.5**10))

    # Textbook Holm-Bonferroni adjustment
    adj = holm_bonferroni_adjust([0.01, 0.04, 0.03, 0.005])
    assert adj == pytest.approx([0.03, 0.06, 0.06, 0.02])

    # Patient-clustered bootstrap CI determinism
    clusters = [f"C{i // 2}" for i in range(12)]
    ci1 = clustered_bootstrap_ci(y, s_good, clusters, lambda yt, yp: float(np.mean((yp >= 0.5) == yt)), n_boot=300, seed=42)
    ci2 = clustered_bootstrap_ci(y, s_good, clusters, lambda yt, yp: float(np.mean((yp >= 0.5) == yt)), n_boot=300, seed=42)
    assert ci1["point"] == pytest.approx(1.0)
    assert ci1 == ci2
