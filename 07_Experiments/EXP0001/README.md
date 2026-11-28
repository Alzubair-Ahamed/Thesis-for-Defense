# Experiment Bundle (`T14`) — `EXP0001` (`ResNet50` Primary Baseline on `REL0001`)

| Header Field | Value |
|---|---|
| `TemplateID` | `T14` (`T14_experiment.md`) |
| `template_version` | `v1.0.0` |
| `entity_id` | `EXP0001` |
| `owner` | Alzubair Ahamed (`232-15-591`) & Md Riyadul Hasan (`232-15-486`) |
| `date` | `2026-11-29` |
| `status` | `Prepared_Awaiting_G09_PASS_And_DEC0013_0015_Signoff` |
| `source_inputs` | [`REL0001`](../../03_Datasets/releases.csv); [`MC0002`](../../06_Models/candidates.csv); [`XAIP0001`](../../04_Labels_XAI_Governance/xai_protocols/XAIP0001.md); [`experiment_plan.md`](../experiment_plan.md) |
| `governing_section` | [OS §5.2–5.5](../../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-05); [STEP-027](../../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-027) |

## 1. Experiment Identity & Controlled Protocol
- **Research Questions:** `RQ1`, `RQ2`, `RQ3` (Primary Reference Anchor; `parent_comparison_id = none`).
- **Dataset Scope (`train`/`val` Only Until `G11`):** `REL0001` (`DS0003 CMMD`, `train = 2,614` [`pos=1,838`, `neg=776`], `val = 560` [`pos=394`, `neg=166`]; `internal_test` & external cohorts blocked).
- **Model & Schedule:** `MC0002` `ResNet50` (`IMAGENET1K_V2`, `BSD-3`), `512x512`, `Stage 1` `5` epochs frozen head (`AdamW lr=3e-4`) -> `Stage 2` up to `20` epochs unfrozen (`AdamW lr=1e-4` backbone, `CosineAnnealingLR`), `pos_weight = 0.4222`, `AMP fp16`, `batch_size = 16`, `early_stopping_patience = 6` monitoring `val_auroc`, `seed = 20261128`.
- **Execution Log & Validation Metrics:** *Pending execution after `EXP0000_smoke` / `G09 PASS` and Owner ratification of `DEC0013–0015`.*
