# Experiment Bundle (`T14`) — `EXP0010` (`ResNet50` Controlled `uint16 CLAHE` Ablation on `REL0002`)

| Header Field | Value |
|---|---|
| `TemplateID` | `T14` (`T14_experiment.md`) |
| `template_version` | `v1.0.0` |
| `entity_id` | `EXP0010` |
| `owner` | Alzubair Ahamed (`232-15-591`) & Md Riyadul Hasan (`232-15-486`) |
| `date` | `2026-11-29` |
| `status` | `Prepared_Awaiting_G09_PASS_And_DEC0013_0015_Signoff` |
| `source_inputs` | [`REL0002`](../../03_Datasets/releases.csv); [`PP0002`](../../05_Preprocessing/reports/PP0002.md); [`MC0002`](../../06_Models/candidates.csv); [`EXP0001`](../EXP0001/README.md) |
| `governing_section` | [OS §5.2–5.5](../../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-05); [STEP-031](../../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-031) |

## 1. Experiment Identity & Single-Factor Contrast (`RQ4`)
- **Research Question:** `RQ4` (`parent_comparison_id = EXP0001`).
- **Sole Varied Factor vs `EXP0001`:** Input dataset release switches cleanly from **`REL0001` (`PP0001`, no CLAHE)** to **`REL0002` (`PP0002`, `uint16 CLAHE` `clip_limit=2.0`, `tile_grid=8x8`)** (`SHA-256: 75f6e84723412d48ba8c5588d72e665ca761a5fb0ae9277f284ace8ba08d6ffd`).
- **Held-Constant Invariants:** Identical `MC0002` `ResNet50` (`IMAGENET1K_V2`), `512x512`, `SPLIT0001` (`train=2,614`, `val=560`), Two-Stage schedule (`5 + 20`), `pos_weight = 0.4222`, `AMP fp16`, `bs = 16`, `seed = 20261128`, `XAIP0001`.
- **Execution Log & Validation Metrics:** *Pending Kaggle execution after `G09 PASS` and Owner ratification of `DEC0013–0015`.*
