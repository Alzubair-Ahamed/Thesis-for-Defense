"""Unit tests for STEP-024/025 config_schema validator and partition custody loader."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path
import numpy as np
import pytest
import yaml

from bc_xai.config_schema import ConfigValidationError, validate_experiment_config
from bc_xai.data.loader import (
    PartitionCustodyError,
    apply_radiographic_train_augmentations,
    compute_pos_weight,
    load_partition_records,
)


def _write_valid_config(tmp_path: Path, overrides: dict | None = None) -> Path:
    cfg = {
        "experiment_id": "EXP0001",
        "research_question_id": "RQ1",
        "purpose": "baseline",
        "parent_comparison_id": "none",
        "approval_record": "DEC0015",
        "source_commit": "1c9b37b",
        "data": {
            "release_id": "REL0001",
            "dataset_id": "DS0003",
            "label_release_id": "LBL0003",
            "split_id": "SPLIT0001",
            "preprocessing_id": "PP0001",
            "release_manifest_sha256": "11a439a22654b70c73933348cbcb98ed5f5bf8dca6cd7b104e4f40faed0bbe65",
            "label_map_sha256": "a6409b1054423b488b18b359e40d4b58a036a9eb7ad6e5758de88782f75d9f98",
            "allowed_partitions": ["train", "val"],
        },
        "model": {
            "candidate_id": "MC0002",
            "framework_and_version": "torch 2.11.0+cu130",
            "architecture": "ResNet50",
            "pretrained_weights_tag": "ResNet50_Weights.IMAGENET1K_V2",
            "pretrained_weights_sha256": "IMAGENET1K_V2_TORCHVISION",
            "weight_license_record": "BSD-3-Clause",
            "input_resolution": 512,
            "transfer_learning_schedule": {
                "stage1_frozen_epochs": 5,
                "stage2_unfrozen_layers": "all",
                "stage2_unfrozen_epochs": 20,
            },
        },
        "training": {
            "seed": 20261128,
            "deterministic_mode": "cudnn_benchmark_false",
            "batch_size": 16,
            "optimizer": "AdamW",
            "lr_stage1": 0.0003,
            "lr_stage2": 0.0001,
            "scheduler": "CosineAnnealingLR",
            "weight_decay": 0.0001,
            "loss_and_imbalance_policy": "pos_weight",
            "precision_mode": "amp",
            "early_stopping_patience": 6,
            "val_selection_metric": "val_auroc",
            "training_only_augmentations": "hflip_0.5_rot10_shift5_scale0.95_1.05_no_vflip",
        },
        "xai_linkage": {
            "xai_protocol_id": "XAIP0001",
            "gradcam_target_layer": "layer4[-1]",
        },
        "runtime": {
            "environment_lock_sha256": "env_model_v1",
            "hardware_record": "Kaggle_2xT4",
        },
        "evaluation_protocol_sha256": "0" * 64,
        "checkpoint_policy": "08_Checkpoints/checkpoint_policy.md",
        "artifact_destination": "/kaggle/working/runs",
    }
    if overrides:
        for k, v in overrides.items():
            cfg[k] = v
    p = tmp_path / "exp_config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return p


def test_config_schema_accepts_valid_and_rejects_nulls_and_test_leakage(tmp_path: Path) -> None:
    valid_p = _write_valid_config(tmp_path)
    res = validate_experiment_config(valid_p, repo_root=Path("."))
    assert res.raw["experiment_id"] == "EXP0001"

    bad_null_p = _write_valid_config(tmp_path, {"source_commit": None})
    with pytest.raises(ConfigValidationError, match="placeholder"):
        validate_experiment_config(bad_null_p, repo_root=Path("."))

    valid_data = yaml.safe_load(valid_p.read_text(encoding="utf-8"))
    valid_data["data"]["allowed_partitions"] = ["train", "internal_test"]
    leak_p = tmp_path / "leak.yaml"
    leak_p.write_text(yaml.safe_dump(valid_data), encoding="utf-8")
    with pytest.raises(ConfigValidationError, match="LEAKAGE BLOCK"):
        validate_experiment_config(leak_p, repo_root=Path("."))

    valid_data["data"]["allowed_partitions"] = ["train", "val"]
    valid_data["xai_linkage"]["gradcam_target_layer"] = "layer1[0]"
    bad_layer_p = tmp_path / "bad_layer.yaml"
    bad_layer_p.write_text(yaml.safe_dump(valid_data), encoding="utf-8")
    with pytest.raises(ConfigValidationError, match="target_layer_map.yaml"):
        validate_experiment_config(bad_layer_p, repo_root=Path("."))


def test_loader_blocks_test_partitions_and_verifies_sha256_and_pos_weight(tmp_path: Path) -> None:
    rel_dir = tmp_path / "REL9999"
    rel_dir.mkdir(parents=True, exist_ok=True)
    mpath = rel_dir / "manifest.csv"
    cols = [
        "ReleaseID",
        "PreprocessingID",
        "SplitID",
        "DatasetID",
        "LabelReleaseID",
        "ImageID",
        "PatientGroupID",
        "ComponentID",
        "primary_partition",
        "BinaryTarget",
        "LabelClass",
        "LocalizationEligible",
        "ImageRelPath",
        "MaskRelPath",
    ]
    with mpath.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerow(["REL9999", "PP0001", "SPLIT0001", "DS0003", "LBL0003", "IMG1", "P1", "C1", "train", "1", "Malignant", "False", "a.png", ""])
        w.writerow(["REL9999", "PP0001", "SPLIT0001", "DS0003", "LBL0003", "IMG2", "P2", "C2", "train", "1", "Malignant", "False", "b.png", ""])
        w.writerow(["REL9999", "PP0001", "SPLIT0001", "DS0003", "LBL0003", "IMG3", "P3", "C3", "train", "0", "Benign", "False", "c.png", ""])
        w.writerow(["REL9999", "PP0001", "SPLIT0001", "DS0003", "LBL0003", "IMG4", "P4", "C4", "internal_test", "0", "Benign", "False", "d.png", ""])
    sha = hashlib.sha256(mpath.read_bytes()).hexdigest()

    with pytest.raises(PartitionCustodyError):
        load_partition_records(rel_dir, partitions=["internal_test"], expected_manifest_sha256=sha)

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_partition_records(rel_dir, partitions=["train"], expected_manifest_sha256="0" * 64)

    train_recs = load_partition_records(rel_dir, partitions=["train"], expected_manifest_sha256=sha)
    assert len(train_recs) == 3
    assert compute_pos_weight(train_recs) == pytest.approx(0.5)

    test_recs = load_partition_records(
        rel_dir, partitions=["internal_test"], expected_manifest_sha256=sha, allow_test_partitions_post_g11=True
    )
    assert len(test_recs) == 1

    # Augmentation sanity: preserves [0, 1] finite bounds.
    img = np.zeros((64, 64), dtype=np.float32)
    img[16:48, 16:48] = 0.6
    aug = apply_radiographic_train_augmentations(img, rng=np.random.default_rng(123))
    assert aug.shape == (64, 64) and np.isfinite(aug).all()
    assert 0.0 <= float(aug.min()) <= float(aug.max()) <= 1.0
