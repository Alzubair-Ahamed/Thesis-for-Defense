# Prospective Experiment Matrix & Training Schedule (`STEP-024` / `UD15`)

- **Document:** `07_Experiments/experiment_plan.md`
- **Status:** **`Draft_Pending_UD15_Ratification`** (Prospective pre-registration prior to `G09` & `STEP-027+` compute)
- **Governing Authority:** [OS §5.1–5.5](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-05), [Blueprint STEP-024](../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-024), [`RESEARCH_QUESTIONS`](../02_Literature/research_questions.md) (`RQ1–RQ4`)
- **Locked Data Anchors:** `SPLIT0001` (`train = 2,614` [`pos=1,838`, `neg=776`], `val = 560` [`pos=394`, `neg=166`]; `internal_test` & `external_*` sealed until `G11`), `REL0001` (`PP0001` baseline), `REL0002` (`PP0002` `uint16 CLAHE`), `XAIP0001`.

---

## 1. Prospective Shared Training Schedule (`UD15` — Matched Invariants Across Benchmark)

| Setting | Pre-Registered Value | Rationale |
|---|---|---|
| **Stage 1 (Frozen Backbone Head Warm-Up)** | `5` epochs, backbone parameters frozen (`requires_grad=False`), classifier head trainable, `AdamW` (`lr=3e-4`, `weight_decay=1e-4`), `CosineAnnealingLR` | Adapts binary `[B, 1]` head on mammogram features before perturbing ImageNet filters |
| **Stage 2 (Unfrozen End-to-End Fine-Tuning)** | Up to `20` epochs, full backbone unfrozen, `AdamW` (`lr=1e-4` backbone / `3e-4` head, `weight_decay=1e-4`), `CosineAnnealingLR` (`eta_min=1e-6`), gradient clip `max_norm=1.0` | Balanced adaptation under `train = 2,614` sample scale |
| **Class-Imbalance Policy (Training-Only)** | Inverse-class `BCEWithLogitsLoss(pos_weight = N_neg / N_pos = 776 / 1838 = 0.4222)` *(mitigates majority-malignant bias; unweighted `pos_weight=1.0` & Focal `gamma=2.0` pre-registered as `EXP0011` ablation)* | Handles `70.3%` Malignant prevalence in `CMMD train` strictly without pre-split oversampling |
| **Batch Size & Precision** | `batch_size = 16`, `AMP fp16` (`torch.amp.autocast('cuda')` + `GradScaler`) on `Tesla T4` (`15.3 GB` VRAM) | Verified `< 3.4 GB` @ `bs=4` across all `9` architectures (`smoketest3`) |
| **Validation Selection Metric & Stopping** | Primary: **`val_auroc`** (`early_stopping_patience = 6` in Stage 2; `best_val_auc` checkpoint retained immutably) | Threshold-free discrimination unaffected by prevalence calibration prior to `G11` |
| **Training-Only Augmentations (`DEC0012`)** | Random `hflip` (`p=0.5`), rotation `±10°`, affine shift `±5%`, scale `[0.95, 1.05]`, intensity scale `±8%`; **zero vertical flip, zero cutout/erasing, zero val augmentation** | Anatomically faithful mammogram transforms applied strictly on `train` |
| **Multi-Seed Repeat Budget** | **`3` fixed seeds:** `20261128`, `20261129`, `20261130` | Captures optimization variance cleanly (`mean ± SD`) under Kaggle `30 hr/wk` budget |

---

## 2. Pre-Registered Experiment Matrix (`EXP0000`–`EXP0019`)

| `EXP` | Layer / Purpose | `RQ` | `MC####` / Arch | `REL####` | Varied Factor vs Anchor | Seeds |
|---|---|---|---|---|---|---|
| `EXP0000_smoke` | `diagnostic_smoke` (`STEP-026`) | `G09` | `MC0002` (`ResNet50`) + `9`-arch 1-batch | `REL0001` | Tiny `64 train / 32 val` end-to-end interrupt/resume + XAI harness | `20261128` |
| **`EXP0001`** | **`baseline`** (`Primary Anchor`) | `RQ1–RQ3` | `MC0002` (`ResNet50`) | `REL0001` | Primary reference baseline (`Two-stage`, `pos_weight=0.4222`) | `20261128` (+ `0013–14` for 3 seeds) |
| `EXP0002` | `arch_benchmark` | `RQ1` | `MC0001` (`VGG16`) | `REL0001` | Backbone architecture vs `EXP0001` | `20261128` |
| `EXP0003` | `arch_benchmark` | `RQ1` | `MC0003` (`DenseNet121`) | `REL0001` | Backbone architecture vs `EXP0001` | `20261128` |
| `EXP0004` | `arch_benchmark` | `RQ1` | `MC0004` (`EfficientNetB0`) | `REL0001` | Backbone architecture vs `EXP0001` | `20261128` |
| `EXP0005` | `arch_benchmark` | `RQ1` | `MC0005` (`InceptionV3`) | `REL0001` | Backbone architecture vs `EXP0001` (`aux_logits=False`, uniform `512x512`) | `20261128` |
| `EXP0006` | `arch_benchmark` | `RQ1` | `MC0006` (`MobileNetV2`) | `REL0001` | Compact edge CNN architecture vs `EXP0001` (`O6`) | `20261128` |
| `EXP0007` | `arch_benchmark` | `RQ1` | `MC0007` (`Xception`) | `REL0001` | Sec. 2 depthwise-separable `timm legacy_xception` vs `EXP0001` | `20261128` |
| `EXP0008` | `arch_benchmark` | `RQ1, RQ4` | `MC0008` (`ConvNeXt-Tiny`) | `REL0001` | Modern 7x7 depthwise CNN Q1 baseline vs `EXP0001` | `20261128` |
| `EXP0009` | `arch_benchmark` | `RQ1, RQ4` | `MC0009` (`Swin-Tiny`) | `REL0001` | Hierarchical shifted-window Vision Transformer vs `EXP0001` | `20261128` |
| `EXP0010` | `ablation` (`CLAHE`) | `RQ4` | `MC0002` (`ResNet50`) | **`REL0002`** | `PP0002` `uint16 CLAHE` vs `PP0001` clean baseline (`EXP0001`) | `20261128` |
| `EXP0011a` | `ablation` (`Loss Unweighted`) | `RQ4` | `MC0002` (`ResNet50`) | `REL0001` | Unweighted `BCE` (`pos_weight=1.0`) vs `EXP0001` | `20261128` |
| `EXP0011b` | `ablation` (`Focal Loss`) | `RQ4` | `MC0002` (`ResNet50`) | `REL0001` | Focal loss (`alpha=0.25, gamma=2.0`) vs `EXP0001` | `20261128` |
| `EXP0012` | `ablation` (`Stage 1 Frozen Only`) | `RQ1` | `MC0002` (`ResNet50`) | `REL0001` | `25` epochs linear-probe only (no Stage 2 unfreeze) vs `EXP0001` | `20261128` |
| `EXP0013–14` | `multi_seed` (`ResNet50`) | `RQ1, RQ3` | `MC0002` (`ResNet50`) | `REL0001` | Fixed seeds `20261129` & `20261130` (`3`-seed `mean ± SD` + XAI seed stability) | `20261129`, `20261130` |
| `EXP0015–16` | `multi_seed` (`Best CNN / DenseNet121`) | `RQ1, RQ3` | `MC0003` (or `Val`-top CNN) | `REL0001` | Fixed seeds `20261129` & `20261130` (`3`-seed comparison) | `20261129`, `20261130` |
| `EXP0017–18` | `multi_seed` (`Modern Baseline`) | `RQ1, RQ3` | `MC0008` (`ConvNeXt-Tiny`) | `REL0001` | Fixed seeds `20261129` & `20261130` (`3`-seed modern CNN variance) | `20261129`, `20261130` |

*(Additional multi-seed repeats for remaining benchmark families or `REL0002 CLAHE` winner may be queued cleanly as new sequential `EXP####` IDs using the exact same `T15` schema before `G11` freeze.)*
