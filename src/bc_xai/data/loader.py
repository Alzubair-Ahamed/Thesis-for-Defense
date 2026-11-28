"""STEP-025: Leakage-guarded REL#### DataLoader and DEC0012 training-only augmentations."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)
SEALED_EVAL_PARTITIONS = frozenset(
    {"internal_test", "external_eval_loc", "external_test_bmcd", "external_test_dmid", "external_test_mias_sfm"}
)


class PartitionCustodyError(PermissionError):
    """Raised when sealed test/external partitions are requested before G11 freeze."""


@dataclass(frozen=True)
class ReleaseSample:
    """Single modeling-eligible prepared scan metadata row from REL####/manifest.csv."""

    release_id: str
    dataset_id: str
    image_id: str
    patient_group_id: str
    component_id: str
    primary_partition: str
    binary_target: int
    label_class: str
    localization_eligible: bool
    image_rel_path: str
    mask_rel_path: str


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_release_dir(release_root: Path) -> Path:
    """Locate REL#### directory containing manifest.csv regardless of archive nesting."""
    if (release_root / "manifest.csv").is_file():
        return release_root
    matches = sorted(release_root.rglob("manifest.csv"))
    if len(matches) == 1:
        return matches[0].parent
    raise FileNotFoundError(f"Could not uniquely resolve REL####/manifest.csv inside {release_root}")


def load_partition_records(
    release_dir: Path,
    partitions: Sequence[str],
    expected_manifest_sha256: str | None = None,
    allow_test_partitions_post_g11: bool = False,
) -> list[ReleaseSample]:
    """Load deterministic REL#### records while enforcing strict G07/G11 partition custody."""
    rel_dir = resolve_release_dir(release_dir)
    manifest_path = rel_dir / "manifest.csv"

    requested = {p.strip() for p in partitions}
    if not requested:
        raise ValueError("Requested partition list must be non-empty.")

    if not allow_test_partitions_post_g11:
        blocked = sorted(requested & SEALED_EVAL_PARTITIONS)
        if blocked:
            raise PartitionCustodyError(
                f"Sealed test/external partition(s) {blocked} cannot be accessed prior to G11 freeze."
            )
        if not requested.issubset({"train", "val"}):
            raise PartitionCustodyError(
                f"Training/validation access limited to {{'train', 'val'}} prior to G11; got {sorted(requested)}"
            )

    if expected_manifest_sha256:
        actual_sha = sha256_file(manifest_path)
        if actual_sha != expected_manifest_sha256:
            raise ValueError(
                f"REL manifest SHA-256 mismatch at {manifest_path}: "
                f"expected {expected_manifest_sha256}, got {actual_sha}"
            )

    samples: list[ReleaseSample] = []
    with manifest_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            part = row["primary_partition"].strip()
            if part not in requested:
                continue
            samples.append(
                ReleaseSample(
                    release_id=row["ReleaseID"],
                    dataset_id=row["DatasetID"],
                    image_id=row["ImageID"],
                    patient_group_id=row["PatientGroupID"],
                    component_id=row["ComponentID"],
                    primary_partition=part,
                    binary_target=int(row["BinaryTarget"]),
                    label_class=row["LabelClass"],
                    localization_eligible=row["LocalizationEligible"] == "True",
                    image_rel_path=row["ImageRelPath"],
                    mask_rel_path=row["MaskRelPath"],
                )
            )
    if not samples:
        raise ValueError(f"Zero records matched partitions={sorted(requested)} in {manifest_path}")
    return samples


def compute_pos_weight(samples: Sequence[ReleaseSample]) -> float:
    """Compute inverse positive-class ratio N_neg / N_pos strictly from train records."""
    if not samples:
        raise ValueError("Empty sample sequence for pos_weight calculation")
    if any(s.primary_partition != "train" for s in samples):
        raise PartitionCustodyError("pos_weight MUST be computed strictly on 'train' partition samples.")
    pos = sum(1 for s in samples if s.binary_target == 1)
    neg = len(samples) - pos
    if pos == 0 or neg == 0:
        raise ValueError(f"Degenerate class counts in train split: pos={pos}, neg={neg}")
    return float(neg) / float(pos)


def apply_radiographic_train_augmentations(
    img_01: np.ndarray,
    rng: np.random.Generator,
    hflip_prob: float = 0.5,
    max_rotate_deg: float = 10.0,
    max_shift_frac: float = 0.05,
    scale_range: tuple[float, float] = (0.95, 1.05),
    brightness_jitter: float = 0.08,
) -> np.ndarray:
    """Apply DEC0012 training-only mammography-safe spatial & contrast augmentations."""
    out = img_01.astype(np.float32, copy=True)
    h, w = out.shape[:2]

    # Radiographically valid horizontal flip only (vertical flip strictly prohibited per DEC0012).
    if hflip_prob > 0.0 and rng.random() < hflip_prob:
        out = np.ascontiguousarray(out[:, ::-1])

    angle = float(rng.uniform(-max_rotate_deg, max_rotate_deg))
    scale = float(rng.uniform(scale_range[0], scale_range[1]))
    tx = float(rng.uniform(-max_shift_frac, max_shift_frac) * w)
    ty = float(rng.uniform(-max_shift_frac, max_shift_frac) * h)
    mat = cv2.getRotationMatrix2D((w * 0.5, h * 0.5), angle, scale)
    mat[0, 2] += tx
    mat[1, 2] += ty
    out = cv2.warpAffine(
        out,
        mat,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0.0,
    )

    gain = float(rng.uniform(1.0 - brightness_jitter, 1.0 + brightness_jitter))
    # Preserve exact padded air zero background while jittering breast parenchyma.
    fg = out > 0.0
    if np.any(fg):
        out[fg] = np.clip(out[fg] * gain, 0.0, 1.0)
    return np.clip(out, 0.0, 1.0).astype(np.float32, copy=False)


def normalize_01_to_rgb_chw(
    img_01: np.ndarray,
    mean: tuple[float, float, float] = IMAGENET_MEAN,
    std: tuple[float, float, float] = IMAGENET_STD,
) -> np.ndarray:
    """Replicate [0, 1] luminance to 3 channels and normalize with fixed channel stats."""
    rgb = np.repeat(img_01[None, :, :], 3, axis=0).astype(np.float32, copy=False)
    m = np.asarray(mean, dtype=np.float32)[:, None, None]
    s = np.asarray(std, dtype=np.float32)[:, None, None]
    return ((rgb - m) / s).astype(np.float32, copy=False)


def load_fit_state_norm(release_dir: Path, policy: str = "imagenet_rgb") -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Resolve normalization constants from train_fit_state.json for imagenet_rgb or train_zscore."""
    if policy == "imagenet_rgb":
        return IMAGENET_MEAN, IMAGENET_STD
    fit_path = resolve_release_dir(release_dir) / "train_fit_state.json"
    payload = json.loads(fit_path.read_text(encoding="utf-8"))
    if payload.get("fit_partition") != "train":
        raise PartitionCustodyError("train_fit_state.json fit_partition != 'train'")
    if policy == "train_zscore":
        gm = float(payload["global_mean_01"])
        gs = float(payload["global_std_01"])
        return (gm, gm, gm), (gs, gs, gs)
    raise ValueError(f"Unsupported normalization policy: {policy!r}")


def build_torch_datasets_and_loaders(
    release_dir: Path,
    train_samples: Sequence[ReleaseSample],
    val_samples: Sequence[ReleaseSample],
    batch_size: int = 16,
    num_workers: int = 2,
    augment_train: bool = True,
    seed: int = 20261128,
    norm_mean: tuple[float, float, float] = IMAGENET_MEAN,
    norm_std: tuple[float, float, float] = IMAGENET_STD,
) -> tuple[Any, Any, Any, Any]:
    """Instantiate PyTorch Dataset & DataLoader pairs keeping augmentation strictly train-only."""
    import torch
    from torch.utils.data import DataLoader, Dataset

    rel_dir = resolve_release_dir(release_dir)

    class _MammogramDataset(Dataset):
        def __init__(self, samples: Sequence[ReleaseSample], is_train: bool) -> None:
            self.samples = list(samples)
            self.is_train = is_train

        def __len__(self) -> int:
            return len(self.samples)

        def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor, dict[str, str]]:
            rec = self.samples[idx]
            img_u16 = cv2.imread(str(rel_dir / rec.image_rel_path), cv2.IMREAD_UNCHANGED)
            if img_u16 is None:
                raise FileNotFoundError(f"Failed to read preprocessed PNG: {rel_dir / rec.image_rel_path}")
            img_01 = img_u16.astype(np.float32) / 65535.0
            if self.is_train and augment_train:
                # Worker-safe local RNG seeded deterministically per sample/worker call.
                worker_seed = torch.initial_seed() ^ (idx * 2654435761)
                rng = np.random.default_rng(worker_seed & 0xFFFFFFFFFFFFFFFF)
                img_01 = apply_radiographic_train_augmentations(img_01, rng=rng)
            chw = normalize_01_to_rgb_chw(img_01, mean=norm_mean, std=norm_std)
            meta = {
                "ImageID": rec.image_id,
                "DatasetID": rec.dataset_id,
                "PatientGroupID": rec.patient_group_id,
                "ComponentID": rec.component_id,
                "primary_partition": rec.primary_partition,
            }
            return (
                torch.from_numpy(chw),
                torch.tensor(float(rec.binary_target), dtype=torch.float32),
                meta,
            )

    def _seed_worker(worker_id: int) -> None:
        w_seed = (torch.initial_seed() + worker_id) % (2**32)
        np.random.seed(w_seed)

    g = torch.Generator()
    g.manual_seed(seed)

    ds_train = _MammogramDataset(train_samples, is_train=True)
    ds_val = _MammogramDataset(val_samples, is_train=False)
    use_pin = torch.cuda.is_available()
    dl_train = DataLoader(
        ds_train,
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=use_pin,
        worker_init_fn=_seed_worker,
        generator=g,
    )
    dl_val = DataLoader(
        ds_val,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=use_pin,
    )
    return ds_train, ds_val, dl_train, dl_val
