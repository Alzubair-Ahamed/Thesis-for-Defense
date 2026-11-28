# Experiment Bundle (`T14`) — `EXP0000_smoke` (`STEP-026 Diagnostic Smoke`)

| Header Field | Value |
|---|---|
| `TemplateID` | `T14` (`T14_experiment.md`) |
| `template_version` | `v1.0.0` |
| `entity_id` | `EXP0000_smoke` |
| `owner` | Alzubair Ahamed (`232-15-591`) & Md Riyadul Hasan (`232-15-486`) |
| `date` | `2026-11-29` |
| `status` | `Ready_For_Diagnostic_Smoke_G09` *(ineligible for G11 model selection)* |
| `source_inputs` | [`REL0001`](../../03_Datasets/releases.csv); [`MC0002`](../../06_Models/candidates.csv); [`XAIP0001`](../../04_Labels_XAI_Governance/xai_protocols/XAIP0001.md) |
| `governing_section` | [OS §5.2–5.4](../../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-05); [STEP-026](../../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-026) |

## 1. Experiment Summary
- **Purpose:** `diagnostic_smoke` (`STEP-026` / `G09` verification of 9-architecture VRAM/Grad-CAM, Epoch-1 interrupt/resume, validation AUROC/ECE, and ROAD/Adebayo/Pointing-Game harness on `64 train / 32 val` subset of `REL0001`).
- **Observed Results:** Pending Kaggle CLI execution of `python 13_Automation/run_experiment.py --config 07_Experiments/EXP0000_smoke/config.yaml --mode diagnostic-smoke ...`.
