"""STEP-024: Strict machine-readable validation for T15 experiment YAML configs."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

import yaml

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_PURPOSES = frozenset({"baseline", "arch_benchmark", "ablation", "multi_seed", "diagnostic_smoke"})
FORBIDDEN_PLACEHOLDERS = frozenset({"", "null", "none", "tbd", "todo", "unresolved / human decision required", "not reported"})
FORBIDDEN_EVAL_PARTITIONS_IN_TRAINING = frozenset(
    {"internal_test", "external_eval_loc", "external_test_bmcd", "external_test_dmid", "external_test_mias_sfm"}
)


class ConfigValidationError(ValueError):
    """Raised when an EXP#### T15 config violates non-null, hash, FK, or leakage rules."""


def _is_placeholder(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str) and val.strip().lower() in FORBIDDEN_PLACEHOLDERS:
        return True
    if isinstance(val, (list, dict)) and len(val) == 0:
        return True
    return False


def _walk_check_no_nulls(obj: Any, prefix: str = "") -> list[str]:
    errors: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if k == "parent_comparison_id" and isinstance(v, str) and v.strip().lower() == "none":
                continue
            if isinstance(v, (dict, list)):
                if len(v) == 0:
                    errors.append(f"Empty container at '{path}'")
                else:
                    errors.extend(_walk_check_no_nulls(v, path))
            elif _is_placeholder(v):
                errors.append(f"Unresolved/null placeholder at '{path}': {v!r}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            errors.extend(_walk_check_no_nulls(item, f"{prefix}[{idx}]"))
    return errors


def _load_registry_keys(csv_path: Path, pk_col: str) -> set[str]:
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        return {row[pk_col].strip() for row in csv.DictReader(handle) if row.get(pk_col, "").strip()}


@dataclass(frozen=True)
class ValidatedExperimentConfig:
    """Validated wrapper around parsed T15 YAML config dictionary."""

    raw: dict[str, Any]
    config_path: Path


def validate_experiment_config(
    config_path: Path,
    repo_root: Path = Path("."),
    allow_test_partitions_post_g11: bool = False,
) -> ValidatedExperimentConfig:
    """Validate T15 YAML completeness, hashes, partition non-leakage, and registry FKs."""
    if not config_path.is_file():
        raise FileNotFoundError(f"Experiment config missing: {config_path}")
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(cfg, dict):
        raise ConfigValidationError(f"Expected YAML mapping root in {config_path}")

    errors: list[str] = []
    required_top = [
        "experiment_id",
        "research_question_id",
        "purpose",
        "parent_comparison_id",
        "approval_record",
        "source_commit",
        "data",
        "model",
        "training",
        "xai_linkage",
        "runtime",
        "evaluation_protocol_sha256",
        "checkpoint_policy",
        "artifact_destination",
    ]
    for key in required_top:
        if key not in cfg:
            errors.append(f"Missing top-level field: '{key}'")

    errors.extend(_walk_check_no_nulls(cfg))

    purpose = str(cfg.get("purpose", "")).strip()
    if purpose and purpose not in ALLOWED_PURPOSES:
        errors.append(f"Invalid purpose {purpose!r}; expected one of {sorted(ALLOWED_PURPOSES)}")

    # Hash format validation across cryptographic lineage anchors.
    data_cfg = cfg.get("data", {}) if isinstance(cfg.get("data"), dict) else {}
    for hkey in ("release_manifest_sha256", "label_map_sha256"):
        hval = str(data_cfg.get(hkey, "")).strip()
        if hval and not SHA256_RE.match(hval):
            errors.append(f"Invalid 64-hex SHA-256 in data.{hkey}: {hval!r}")

    for top_hkey in ("evaluation_protocol_sha256",):
        hval = str(cfg.get(top_hkey, "")).strip()
        if hval and not SHA256_RE.match(hval):
            errors.append(f"Invalid 64-hex SHA-256 in {top_hkey}: {hval!r}")

    # Strict training partition isolation guard (OS §5.2).
    allowed_parts = data_cfg.get("allowed_partitions", [])
    if not isinstance(allowed_parts, list) or not allowed_parts:
        errors.append("data.allowed_partitions must be a non-empty list")
    elif not allow_test_partitions_post_g11:
        part_set = {str(p).strip() for p in allowed_parts}
        forbidden_hit = sorted(part_set & FORBIDDEN_EVAL_PARTITIONS_IN_TRAINING)
        if forbidden_hit:
            errors.append(
                f"LEAKAGE BLOCK: Training config requests sealed test/external partition(s): {forbidden_hit}"
            )
        if not part_set.issubset({"train", "val"}):
            errors.append(
                f"LEAKAGE BLOCK: Training data.allowed_partitions must subset {{'train', 'val'}}, got {sorted(part_set)}"
            )

    # Registry foreign-key alignment checks against Tier-1 CSVs when present in repo_root.
    rel_csv = repo_root / "03_Datasets" / "releases.csv"
    cand_csv = repo_root / "06_Models" / "candidates.csv"
    xaip_csv = repo_root / "04_Labels_XAI_Governance" / "xai_protocol_registry.csv"
    tmap_yaml = repo_root / "04_Labels_XAI_Governance" / "xai_protocols" / "target_layer_map.yaml"

    if rel_csv.is_file() and isinstance(data_cfg, dict):
        rels = _load_registry_keys(rel_csv, "REL")
        rid = str(data_cfg.get("release_id", "")).strip()
        if rid and rid not in rels:
            errors.append(f"Unknown data.release_id {rid!r} (not in 03_Datasets/releases.csv)")

    model_cfg = cfg.get("model", {}) if isinstance(cfg.get("model"), dict) else {}
    if cand_csv.is_file() and model_cfg:
        cands = _load_registry_keys(cand_csv, "MC")
        mc = str(model_cfg.get("candidate_id", "")).strip()
        if mc and mc not in cands:
            errors.append(f"Unknown model.candidate_id {mc!r} (not in 06_Models/candidates.csv)")

    xai_cfg = cfg.get("xai_linkage", {}) if isinstance(cfg.get("xai_linkage"), dict) else {}
    if xaip_csv.is_file() and xai_cfg:
        xaips = _load_registry_keys(xaip_csv, "XAIP")
        xid = str(xai_cfg.get("xai_protocol_id", "")).strip()
        if xid and xid not in xaips:
            errors.append(f"Unknown xai_linkage.xai_protocol_id {xid!r}")

    if tmap_yaml.is_file() and xai_cfg and model_cfg:
        tmap = yaml.safe_load(tmap_yaml.read_text(encoding="utf-8")) or {}
        arches = tmap.get("architectures", {})
        mc = str(model_cfg.get("candidate_id", "")).strip()
        matching = [v for k, v in arches.items() if k.startswith(f"{mc}_")]
        tlayer = str(xai_cfg.get("gradcam_target_layer", "")).strip()
        if matching and tlayer:
            valid_layers = {
                str(matching[0].get("primary_cam_layer", "")),
                str(matching[0].get("fallback_cam_layer", "")),
            }
            if tlayer not in valid_layers:
                errors.append(
                    f"gradcam_target_layer {tlayer!r} does not match bound target_layer_map.yaml for {mc}: {sorted(valid_layers)}"
                )

    train_cfg = cfg.get("training", {}) if isinstance(cfg.get("training"), dict) else {}
    if isinstance(train_cfg, dict):
        aug = str(train_cfg.get("training_only_augmentations", "")).lower()
        if "vertical_flip" in aug and "no vertical" not in aug and "vflip=0" not in aug:
            errors.append("Anatomically invalid vertical_flip detected in training_only_augmentations")
        if train_cfg.get("val_selection_metric") not in {"val_auroc", "val_pr_auc"}:
            errors.append(
                f"training.val_selection_metric must be 'val_auroc' or 'val_pr_auc', got {train_cfg.get('val_selection_metric')!r}"
            )

    if errors:
        raise ConfigValidationError("Config validation failed:\n  - " + "\n  - ".join(errors))

    return ValidatedExperimentConfig(raw=cfg, config_path=config_path)
