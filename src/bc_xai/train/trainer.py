"""STEP-025: Two-stage transfer learning trainer with AMP fp16, imbalance handling, and atomic recovery."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import time
from typing import Any

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from bc_xai.data.loader import (
    build_torch_datasets_and_loaders,
    compute_pos_weight,
    load_fit_state_norm,
    load_partition_records,
    sha256_file,
)
from bc_xai.models.factory import build_model_bundle, count_model_parameters


class BinaryFocalLoss:
    """Numerically stable binary focal loss over pre-sigmoid logits z_mal."""

    def __init__(self, alpha: float = 0.25, gamma: float = 2.0) -> None:
        self.alpha = float(alpha)
        self.gamma = float(gamma)

    def __call__(self, logits: Any, targets: Any) -> Any:
        import torch
        import torch.nn.functional as F

        bce = F.binary_cross_entropy_with_logits(logits, targets, reduction="none")
        pt = torch.exp(-bce)
        alpha_t = self.alpha * targets + (1.0 - self.alpha) * (1.0 - targets)
        return (alpha_t * ((1.0 - pt) ** self.gamma) * bce).mean()


def _seed_everything(seed: int) -> None:
    import torch

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _atomic_save_checkpoint(
    path: Path,
    payload: dict[str, Any],
    backup_dir: Path | None = None,
) -> str:
    import torch

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".pt.tmp")
    torch.save(payload, tmp_path)
    os.replace(tmp_path, path)
    digest = sha256_file(path)

    if backup_dir is not None:
        backup_dir.mkdir(parents=True, exist_ok=True)
        bak_path = backup_dir / path.name
        shutil.copy2(path, bak_path)
        if sha256_file(bak_path) != digest:
            raise IOError(f"Tier-3 backup SHA-256 verification failed for {bak_path}")
    return digest


def _capture_rng_states() -> dict[str, Any]:
    import torch

    return {
        "python_random": random.getstate(),
        "numpy_rng": np.random.get_state(),
        "torch_cpu_rng": torch.get_rng_state(),
        "torch_cuda_rng_all": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
    }


def _restore_rng_states(rng_states: dict[str, Any]) -> None:
    import torch

    random.setstate(rng_states["python_random"])
    np.random.set_state(rng_states["numpy_rng"])
    torch.set_rng_state(rng_states["torch_cpu_rng"].cpu())
    if torch.cuda.is_available() and rng_states.get("torch_cuda_rng_all") is not None:
        torch.cuda.set_rng_state_all([t.cpu() for t in rng_states["torch_cuda_rng_all"]])


@dataclass(frozen=True)
class TrainRunResult:
    """Summary metrics, artifact paths, and SHA-256 checksums for one EXP/RUN execution."""

    experiment_id: str
    run_id: str
    best_val_auroc: float
    best_val_pr_auc: float
    best_epoch: int
    total_epochs_ran: int
    best_ckpt_path: Path
    best_ckpt_sha256: str
    last_ckpt_path: Path
    last_ckpt_sha256: str
    history_csv_path: Path
    val_predictions_csv_path: Path
    summary_json_path: Path


def _build_criterion(policy: str, train_samples: Any, device: Any) -> Any:
    import torch
    import torch.nn as nn

    pol = policy.strip().lower()
    if pol in {"pos_weight", "inverse_freq", "weighted_bce"}:
        pw = compute_pos_weight(train_samples)
        return nn.BCEWithLogitsLoss(pos_weight=torch.tensor([pw], dtype=torch.float32, device=device))
    if pol in {"unweighted", "bce"}:
        return nn.BCEWithLogitsLoss()
    if pol in {"focal", "focal_loss"}:
        return BinaryFocalLoss(alpha=0.25, gamma=2.0)
    raise ValueError(f"Unsupported loss_and_imbalance_policy: {policy!r}")


def _evaluate_loader(model: Any, loader: Any, criterion: Any, device: Any, use_amp: bool) -> tuple[float, float, float, list[dict[str, Any]]]:
    import torch

    model.eval()
    total_loss = 0.0
    preds: list[dict[str, Any]] = []
    logits_all: list[float] = []
    ys_all: list[int] = []

    with torch.no_grad():
        for xb, yb, meta in loader:
            xb = xb.to(device, non_blocking=True)
            yb_col = yb.unsqueeze(1).to(device, non_blocking=True)
            with torch.amp.autocast(device_type=device.type, enabled=use_amp):
                out = model(xb)
                loss = criterion(out, yb_col)
            probs = torch.sigmoid(out).squeeze(1).float().cpu().numpy()
            raw_logits = out.squeeze(1).float().cpu().numpy()
            y_np = yb.numpy().astype(int)
            total_loss += float(loss.item()) * xb.size(0)
            for i in range(len(y_np)):
                logits_all.append(float(raw_logits[i]))
                ys_all.append(int(y_np[i]))
                preds.append(
                    {
                        "ImageID": meta["ImageID"][i],
                        "DatasetID": meta["DatasetID"][i],
                        "PatientGroupID": meta["PatientGroupID"][i],
                        "ComponentID": meta["ComponentID"][i],
                        "y_true": int(y_np[i]),
                        "z_mal_logit": float(raw_logits[i]),
                        "p_raw": float(probs[i]),
                    }
                )

    p_all = [row["p_raw"] for row in preds]
    val_loss = total_loss / max(1, len(preds))
    val_auroc = float(roc_auc_score(ys_all, p_all)) if len(set(ys_all)) > 1 else float("nan")
    val_pr_auc = float(average_precision_score(ys_all, p_all)) if len(set(ys_all)) > 1 else float("nan")
    return val_loss, val_auroc, val_pr_auc, preds


def run_training_experiment(
    cfg: dict[str, Any],
    release_dir: Path,
    output_dir: Path,
    run_id: str = "RUN0001",
    pretrained: bool = True,
    resume_ckpt: Path | None = None,
    backup_dir: Path | None = None,
    max_train_samples: int | None = None,
    max_val_samples: int | None = None,
    num_workers: int = 2,
) -> TrainRunResult:
    """Execute validated two-stage training with strict train/val isolation and recovery."""
    import torch

    exp_id = str(cfg["experiment_id"])
    data_cfg = cfg["data"]
    model_cfg = cfg["model"]
    train_cfg = cfg["training"]
    sched_cfg = model_cfg["transfer_learning_schedule"]

    seed = int(train_cfg["seed"])
    _seed_everything(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = (str(train_cfg.get("precision_mode", "amp")).lower() == "amp") and (device.type == "cuda")

    train_samples = load_partition_records(
        release_dir,
        partitions=["train"],
        expected_manifest_sha256=str(data_cfg["release_manifest_sha256"]),
    )
    val_samples = load_partition_records(
        release_dir,
        partitions=["val"],
        expected_manifest_sha256=str(data_cfg["release_manifest_sha256"]),
    )
    if max_train_samples is not None:
        pos = [s for s in train_samples if s.binary_target == 1][: max_train_samples // 2]
        neg = [s for s in train_samples if s.binary_target == 0][: max_train_samples - len(pos)]
        train_samples = pos + neg
    if max_val_samples is not None:
        pos_v = [s for s in val_samples if s.binary_target == 1][: max_val_samples // 2]
        neg_v = [s for s in val_samples if s.binary_target == 0][: max_val_samples - len(pos_v)]
        val_samples = pos_v + neg_v

    norm_mean, norm_std = load_fit_state_norm(release_dir, policy="imagenet_rgb")
    _, _, dl_train, dl_val = build_torch_datasets_and_loaders(
        release_dir=release_dir,
        train_samples=train_samples,
        val_samples=val_samples,
        batch_size=int(train_cfg["batch_size"]),
        num_workers=num_workers,
        augment_train=True,
        seed=seed,
        norm_mean=norm_mean,
        norm_std=norm_std,
    )

    model, spec, _, _ = build_model_bundle(
        candidate_id=str(model_cfg["candidate_id"]),
        pretrained=pretrained,
        target_layer_override=str(cfg["xai_linkage"]["gradcam_target_layer"]),
    )
    model = model.to(device)
    criterion = _build_criterion(str(train_cfg["loss_and_imbalance_policy"]), train_samples, device)

    s1_epochs = int(sched_cfg["stage1_frozen_epochs"])
    s2_epochs = int(sched_cfg["stage2_unfrozen_epochs"])
    total_epochs = s1_epochs + s2_epochs
    lr_s1 = float(train_cfg["lr_stage1"])
    lr_s2 = float(train_cfg["lr_stage2"])
    wd = float(train_cfg["weight_decay"])
    patience = int(train_cfg["early_stopping_patience"])
    sel_metric = str(train_cfg["val_selection_metric"])

    def _make_stage_optim(stage: int) -> tuple[Any, Any]:
        head_p, trunk_p = model.parameter_groups()
        if stage == 1:
            model.set_backbone_trainable(False)
            opt = torch.optim.AdamW(head_p, lr=lr_s1, weight_decay=wd)
            sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, s1_epochs), eta_min=1e-6)
        else:
            model.set_backbone_trainable(True)
            opt = torch.optim.AdamW(
                [{"params": trunk_p, "lr": lr_s2}, {"params": head_p, "lr": lr_s1}],
                weight_decay=wd,
            )
            sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, s2_epochs), eta_min=1e-6)
        return opt, sched

    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    run_dir = output_dir / exp_id / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir = run_dir / "checkpoints"

    start_epoch = 1
    current_stage = 1 if s1_epochs > 0 else 2
    optimizer, scheduler = _make_stage_optim(current_stage)
    best_metric = -1.0
    best_epoch = 0
    best_val_pr_auc = -1.0
    best_preds: list[dict[str, Any]] = []
    no_improve = 0
    history: list[dict[str, Any]] = []
    best_ckpt_path = ckpt_dir / f"{exp_id}_{run_id}_best.pt"
    best_ckpt_sha = ""

    if resume_ckpt is not None:
        ck = torch.load(resume_ckpt, map_location=device, weights_only=False)
        current_stage = int(ck["stage"])
        optimizer, scheduler = _make_stage_optim(current_stage)
        model.load_state_dict(ck["model_state_dict"])
        optimizer.load_state_dict(ck["optimizer_state_dict"])
        scheduler.load_state_dict(ck["scheduler_state_dict"])
        if ck.get("scaler_state_dict") is not None and use_amp:
            scaler.load_state_dict(ck["scaler_state_dict"])
        _restore_rng_states(ck["rng_states"])
        start_epoch = int(ck["epoch"]) + 1
        best_metric = float(ck["best_val_metric"])
        best_epoch = int(ck.get("best_epoch", 0))
        no_improve = int(ck.get("early_stop_counter", 0))
        history = list(ck.get("history", []))

    for epoch in range(start_epoch, total_epochs + 1):
        target_stage = 1 if epoch <= s1_epochs else 2
        if target_stage != current_stage:
            current_stage = target_stage
            optimizer, scheduler = _make_stage_optim(current_stage)
            no_improve = 0  # Reset patience on Stage 2 unfreeze transition.

        t0 = time.perf_counter()
        if device.type == "cuda":
            torch.cuda.reset_peak_memory_stats()

        model.train()
        train_loss_sum = 0.0
        for xb, yb, _ in dl_train:
            xb = xb.to(device, non_blocking=True)
            yb_col = yb.unsqueeze(1).to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, enabled=use_amp):
                out = model(xb)
                loss = criterion(out, yb_col)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            scaler.step(optimizer)
            scaler.update()
            train_loss_sum += float(loss.item()) * xb.size(0)
        scheduler.step()

        train_loss = train_loss_sum / max(1, len(train_samples))
        val_loss, val_auroc, val_pr_auc, val_preds = _evaluate_loader(model, dl_val, criterion, device, use_amp)
        monitored = val_auroc if sel_metric == "val_auroc" else val_pr_auc
        monitored_val = monitored if np.isfinite(monitored) else 0.0
        elapsed = time.perf_counter() - t0
        peak_vram = torch.cuda.max_memory_allocated() / (1024**2) if device.type == "cuda" else 0.0
        lr_cur = float(optimizer.param_groups[0]["lr"])

        history.append(
            {
                "epoch": epoch,
                "stage": current_stage,
                "train_loss": round(train_loss, 6),
                "val_loss": round(val_loss, 6),
                "val_auroc": round(val_auroc, 6) if np.isfinite(val_auroc) else None,
                "val_pr_auc": round(val_pr_auc, 6) if np.isfinite(val_pr_auc) else None,
                "lr": lr_cur,
                "epoch_sec": round(elapsed, 2),
                "peak_vram_mib": round(peak_vram, 1),
            }
        )

        prev_best_ckpt = best_ckpt_path if best_ckpt_sha else None
        if monitored_val > best_metric:
            best_metric = monitored_val
            best_val_pr_auc = float(val_pr_auc) if np.isfinite(val_pr_auc) else 0.0
            best_epoch = epoch
            best_preds = val_preds
            no_improve = 0
            best_ckpt_path = ckpt_dir / f"{exp_id}_{run_id}_epoch{epoch:02d}_best.pt"
            best_ckpt_sha = _atomic_save_checkpoint(
                best_ckpt_path,
                {
                    "experiment_id": exp_id,
                    "run_id": run_id,
                    "candidate_id": spec.candidate_id,
                    "epoch": epoch,
                    "stage": current_stage,
                    "role": "best_val_auc",
                    "model_state_dict": model.state_dict(),
                    "optimizer_state_dict": optimizer.state_dict(),
                    "scheduler_state_dict": scheduler.state_dict(),
                    "scaler_state_dict": scaler.state_dict() if use_amp else None,
                    "best_val_metric": best_metric,
                    "best_epoch": best_epoch,
                    "early_stop_counter": no_improve,
                    "history": history,
                    "rng_states": _capture_rng_states(),
                    "effective_config": cfg,
                    "release_manifest_sha256": str(data_cfg["release_manifest_sha256"]),
                },
                backup_dir=backup_dir,
            )
            if prev_best_ckpt is not None and prev_best_ckpt != best_ckpt_path and prev_best_ckpt.is_file():
                prev_best_ckpt.unlink()
        else:
            if current_stage == 2:
                no_improve += 1

        last_ckpt_path = ckpt_dir / f"{exp_id}_{run_id}_epoch{epoch:02d}_last.pt"
        last_ckpt_sha = _atomic_save_checkpoint(
            last_ckpt_path,
            {
                "experiment_id": exp_id,
                "run_id": run_id,
                "candidate_id": spec.candidate_id,
                "epoch": epoch,
                "stage": current_stage,
                "role": "last",
                "model_state_dict": model.state_dict(),
                "optimizer_state_dict": optimizer.state_dict(),
                "scheduler_state_dict": scheduler.state_dict(),
                "scaler_state_dict": scaler.state_dict() if use_amp else None,
                "best_val_metric": best_metric,
                "best_epoch": best_epoch,
                "early_stop_counter": no_improve,
                "history": history,
                "rng_states": _capture_rng_states(),
                "effective_config": cfg,
                "release_manifest_sha256": str(data_cfg["release_manifest_sha256"]),
            },
            backup_dir=backup_dir,
        )
        # Keep only the latest epoch *_last.pt to stay well inside Kaggle's 20 GB /kaggle/working quota.
        for old_last in ckpt_dir.glob(f"{exp_id}_{run_id}_epoch*_last.pt"):
            if old_last != last_ckpt_path:
                old_last.unlink()

        if current_stage == 2 and patience > 0 and no_improve >= patience:
            break

    history_csv = run_dir / "metrics_history.csv"
    with history_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(history[0].keys()))
        writer.writeheader()
        writer.writerows(history)

    val_pred_csv = run_dir / "val_predictions.csv"
    if not best_preds:
        _, _, _, best_preds = _evaluate_loader(model, dl_val, criterion, device, use_amp)
    with val_pred_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(best_preds[0].keys()))
        writer.writeheader()
        writer.writerows(best_preds)

    total_params, _ = count_model_parameters(model)
    summary_json = run_dir / "run_manifest.json"
    summary_payload = {
        "experiment_id": exp_id,
        "run_id": run_id,
        "candidate_id": spec.candidate_id,
        "architecture": spec.name,
        "total_params": total_params,
        "train_samples": len(train_samples),
        "val_samples": len(val_samples),
        "best_epoch": best_epoch,
        "best_val_auroc": best_metric if sel_metric == "val_auroc" else None,
        "best_val_pr_auc": best_val_pr_auc,
        "best_ckpt_path": best_ckpt_path.as_posix(),
        "best_ckpt_sha256": best_ckpt_sha,
        "last_ckpt_path": last_ckpt_path.as_posix(),
        "last_ckpt_sha256": last_ckpt_sha,
        "val_predictions_sha256": sha256_file(val_pred_csv),
        "history": history,
    }
    summary_json.write_text(json.dumps(summary_payload, indent=2) + "\n", encoding="utf-8")

    return TrainRunResult(
        experiment_id=exp_id,
        run_id=run_id,
        best_val_auroc=best_metric,
        best_val_pr_auc=best_val_pr_auc,
        best_epoch=best_epoch,
        total_epochs_ran=len(history),
        best_ckpt_path=best_ckpt_path,
        best_ckpt_sha256=best_ckpt_sha,
        last_ckpt_path=last_ckpt_path,
        last_ckpt_sha256=last_ckpt_sha,
        history_csv_path=history_csv,
        val_predictions_csv_path=val_pred_csv,
        summary_json_path=summary_json,
    )
