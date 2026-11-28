"""CLI runner for STEP-026 diagnostic smoke & STEP-027+ Kaggle/Colab training & val eval."""

from __future__ import annotations

import argparse
import csv
import gc
import json
import sys
from pathlib import Path

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from typing import Any

import numpy as np

from bc_xai.config_schema import validate_experiment_config
from bc_xai.data.loader import build_torch_datasets_and_loaders, load_fit_state_norm, load_partition_records
from bc_xai.eval.metrics import (
    aggregate_component_predictions,
    apply_temperature_scaling,
    compute_classification_metrics,
    compute_ece_and_brier,
    compute_roi_localization_metrics,
    fit_temperature_scaler,
    select_sensitivity_threshold,
    select_youden_threshold,
)
from bc_xai.eval.stats import clustered_bootstrap_ci
from bc_xai.models.factory import ARCHITECTURE_SPECS, build_model_bundle
from bc_xai.train.trainer import run_training_experiment
from bc_xai.xai.engine import (
    compute_perturbation_faithfulness,
    evaluate_perturbation_stability,
    extract_attribution_map,
    run_adebayo_sanity_suite,
)


def run_validation_suite(val_pred_csv: Path, out_json: Path) -> dict[str, Any]:
    """Compute RF09 + Q1 metrics, calibration, and patient-clustered CIs from val_predictions.csv."""
    with val_pred_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    y_true = np.array([int(r["y_true"]) for r in rows], dtype=int)
    logits = np.array([float(r["z_mal_logit"]) for r in rows], dtype=float)
    probs = np.array([float(r["p_raw"]) for r in rows], dtype=float)
    comps = [r["ComponentID"] for r in rows]

    youden_thr = select_youden_threshold(y_true, probs)
    sens95_thr = select_sensitivity_threshold(y_true, probs, min_sensitivity=0.95)
    temp = fit_temperature_scaler(logits, y_true)
    p_cal = apply_temperature_scaling(logits, temp)

    img_metrics = compute_classification_metrics(y_true, probs, threshold=youden_thr)
    comp_ids, comp_y, comp_p = aggregate_component_predictions(comps, y_true, probs, agg_mode="mean")
    comp_metrics = compute_classification_metrics(comp_y, comp_p, threshold=youden_thr)
    cal_raw = compute_ece_and_brier(y_true, probs, n_bins=15)
    cal_post = compute_ece_and_brier(y_true, p_cal, n_bins=15)

    from sklearn.metrics import roc_auc_score

    auroc_ci = clustered_bootstrap_ci(
        y_true,
        probs,
        comps,
        metric_fn=lambda y, p: float(roc_auc_score(y, p)),
        n_boot=2000,
        seed=20261128,
    )

    payload = {
        "n_images": len(rows),
        "n_components": len(comp_ids),
        "val_youden_threshold": youden_thr,
        "val_sens95_threshold": sens95_thr,
        "fitted_temperature": temp,
        "image_level_metrics": img_metrics,
        "component_level_metrics": comp_metrics,
        "calibration_raw": {"ece": cal_raw["ece"], "brier": cal_raw["brier"]},
        "calibration_temp_scaled": {"ece": cal_post["ece"], "brier": cal_post["brier"]},
        "image_auroc_clustered_95ci": auroc_ci,
    }
    out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def run_diagnostic_smoke(
    cfg: dict[str, Any],
    release_dir: Path,
    output_dir: Path,
    backup_dir: Path | None,
    pretrained: bool,
) -> dict[str, Any]:
    """Execute STEP-026 smoke training, interruption resume, 9-arch VRAM/CAM, and XAI harness."""
    import torch

    exp_id = str(cfg["experiment_id"])
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    # 1. Verify 1-batch forward/backward/Grad-CAM across all 9 MC0001..MC0009 models.
    arch_checks: list[dict[str, Any]] = []
    x_syn = torch.randn(2, 3, 512, 512, device=device)
    y_syn = torch.tensor([[1.0], [0.0]], device=device)
    crit = torch.nn.BCEWithLogitsLoss()
    for cid in sorted(ARCHITECTURE_SPECS):
        if device.type == "cuda":
            torch.cuda.reset_peak_memory_stats()
        mdl, spec, tlayer, rfn = build_model_bundle(cid, pretrained=False)
        mdl = mdl.to(device)
        mdl.train()
        out = mdl(x_syn)
        loss = crit(out, y_syn)
        loss.backward()
        cmap, collapsed = extract_attribution_map(mdl, x_syn[:1], tlayer, method="Grad-CAM", reshape_transform=rfn)
        vram = torch.cuda.max_memory_allocated() / (1024**2) if device.type == "cuda" else 0.0
        arch_checks.append(
            {
                "candidate_id": cid,
                "architecture": spec.name,
                "loss": round(float(loss.item()), 4),
                "collapsed": collapsed,
                "cam_max": round(float(cmap.max()), 4),
                "peak_vram_mib_bs2": round(vram, 1),
            }
        )
        del mdl, out, loss, cmap
        gc.collect()
        if device.type == "cuda":
            torch.cuda.empty_cache()

    # 2. Epoch-1 train + interrupt checkpoint save, then resume Epoch 2.
    smoke_cfg_ep1 = json.loads(json.dumps(cfg))
    smoke_cfg_ep1["model"]["transfer_learning_schedule"]["stage1_frozen_epochs"] = 1
    smoke_cfg_ep1["model"]["transfer_learning_schedule"]["stage2_unfrozen_epochs"] = 0
    res1 = run_training_experiment(
        cfg=smoke_cfg_ep1,
        release_dir=release_dir,
        output_dir=output_dir,
        run_id="RUN0001_interrupt",
        pretrained=pretrained,
        backup_dir=backup_dir,
        max_train_samples=64,
        max_val_samples=32,
        num_workers=0,
    )

    smoke_cfg_ep2 = json.loads(json.dumps(cfg))
    smoke_cfg_ep2["model"]["transfer_learning_schedule"]["stage1_frozen_epochs"] = 1
    smoke_cfg_ep2["model"]["transfer_learning_schedule"]["stage2_unfrozen_epochs"] = 1
    res2 = run_training_experiment(
        cfg=smoke_cfg_ep2,
        release_dir=release_dir,
        output_dir=output_dir,
        run_id="RUN0002_resumed",
        pretrained=False,
        resume_ckpt=res1.last_ckpt_path,
        backup_dir=backup_dir,
        max_train_samples=64,
        max_val_samples=32,
        num_workers=0,
    )

    val_summary = run_validation_suite(
        res2.val_predictions_csv_path,
        output_dir / exp_id / "RUN0002_resumed" / "val_eval_summary.json",
    )

    # 3. Smoke XAI harness on reloaded best checkpoint (val sample + synthetic ROI only).
    mdl, spec, tlayer, rfn = build_model_bundle(str(cfg["model"]["candidate_id"]), pretrained=False)
    ck = torch.load(res2.best_ckpt_path, map_location=device, weights_only=False)
    mdl.load_state_dict(ck["model_state_dict"])
    mdl = mdl.to(device).eval()

    val_samples = load_partition_records(release_dir, ["val"], str(cfg["data"]["release_manifest_sha256"]))[:4]
    norm_m, norm_s = load_fit_state_norm(release_dir, "imagenet_rgb")
    _, _, _, dl_val = build_torch_datasets_and_loaders(
        release_dir, val_samples, val_samples, batch_size=1, num_workers=0, augment_train=False, norm_mean=norm_m, norm_std=norm_s
    )
    vx, _, _ = next(iter(dl_val))
    vx = vx.to(device)
    attr_map, collapsed = extract_attribution_map(mdl, vx, tlayer, method="Grad-CAM", reshape_transform=rfn)
    faith = compute_perturbation_faithfulness(mdl, vx, attr_map, step_pct=20)
    adebayo = run_adebayo_sanity_suite(mdl, vx, tlayer, method="Grad-CAM", reshape_transform=rfn)
    stab = evaluate_perturbation_stability(mdl, vx, tlayer, method="Grad-CAM", reshape_transform=rfn)
    py, px = np.unravel_index(int(np.argmax(attr_map)), attr_map.shape)
    syn_roi = np.zeros_like(attr_map, dtype=np.uint8)
    syn_roi[max(0, py - 15) : min(512, py + 15), max(0, px - 15) : min(512, px + 15)] = 1
    loc = compute_roi_localization_metrics(attr_map, syn_roi)

    report = {
        "experiment_id": exp_id,
        "arch_1batch_checks": arch_checks,
        "interrupt_ckpt_sha256": res1.last_ckpt_sha256,
        "resumed_val_auroc": res2.best_val_auroc,
        "val_eval_summary": val_summary,
        "xai_smoke": {
            "collapsed": collapsed,
            "faithfulness_20pct_grid": faith,
            "adebayo": adebayo,
            "stability": stab,
            "synthetic_roi_loc": loc,
        },
    }
    smoke_report_path = output_dir / exp_id / "diagnostic_smoke_report.json"
    smoke_report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="BC-XAI Kaggle/Colab Training & Smoke Runner")
    parser.add_argument("--config", type=Path, required=True, help="Path to validated T15 config YAML")
    parser.add_argument("--mode", choices=["train", "diagnostic-smoke"], default="train")
    parser.add_argument("--release-dir", type=Path, required=True, help="Path to REL0001 or REL0002")
    parser.add_argument("--output-dir", type=Path, default=Path("runs"), help="Output run dir (e.g. /kaggle/working/runs)")
    parser.add_argument("--backup-dir", type=Path, default=None, help="Optional Tier-3 Drive/backup mirror dir")
    parser.add_argument("--run-id", default="RUN0001")
    parser.add_argument("--resume", type=Path, default=None)
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--no-pretrained", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    validated = validate_experiment_config(args.config, repo_root=args.repo_root, allow_test_partitions_post_g11=False)
    cfg = validated.raw

    if args.mode == "diagnostic-smoke":
        report = run_diagnostic_smoke(
            cfg=cfg,
            release_dir=args.release_dir,
            output_dir=args.output_dir,
            backup_dir=args.backup_dir,
            pretrained=not args.no_pretrained,
        )
        print(
            f"SMOKE PASSED ({report['experiment_id']}): "
            f"val_auroc={report['resumed_val_auroc']:.4f}, "
            f"del_auc={report['xai_smoke']['faithfulness_20pct_grid']['deletion_auc']:.4f}, "
            f"adebayo_rho={report['xai_smoke']['adebayo']['full_top_block_spearman_rho']:.4f}"
        )
        return 0

    res = run_training_experiment(
        cfg=cfg,
        release_dir=args.release_dir,
        output_dir=args.output_dir,
        run_id=args.run_id,
        pretrained=not args.no_pretrained,
        resume_ckpt=args.resume,
        backup_dir=args.backup_dir,
        num_workers=args.workers,
    )
    eval_summary = run_validation_suite(
        res.val_predictions_csv_path,
        args.output_dir / res.experiment_id / res.run_id / "val_eval_summary.json",
    )
    print(
        f"TRAIN PASSED ({res.experiment_id}/{res.run_id}): "
        f"best_epoch={res.best_epoch}, best_val_auroc={res.best_val_auroc:.4f}, "
        f"val_pr_auc={res.best_val_pr_auc:.4f}, ece_raw={eval_summary['calibration_raw']['ece']:.4f}, "
        f"ece_cal={eval_summary['calibration_temp_scaled']['ece']:.4f}, best_ckpt_sha256={res.best_ckpt_sha256}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
