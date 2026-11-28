# Phase-2 Deep Learning, XAI & Statistical Runtime (`environment/model/`)

| Field | Value |
|---|---|
| `TemplateID` | `T01` (`readme.md`) |
| `Folder` | `environment/model/` |
| `Owner` | Alzubair Ahamed (`232-15-591`, Model/XAI Lead) & Md Riyadul Hasan (`232-15-486`, Evaluation Lead) |
| `Governing Section` | [OS §10.3](../../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-10); [Blueprint STEP-023](../../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-023); [DEC0013](../../01_Project_Management/decision_log/DEC0013.md) |
| `Sensitivity Tier` | Tier-1 Source Control (Zero credentials, tokens, or patient data allowed) |

## Purpose
Provides the isolated, pinned Phase-2 runtime for Cloud NVIDIA GPU training, Grad-CAM / XAI attribution extraction (`XAIP0001`), calibration, and paired statistical testing (`UD13`, `UD14`), completely decoupled from Phase-1 (`environment/data/`).

## Contents
- `requirements.in` — Unpinned base package specification (`PyTorch`, `torchvision`, `timm`, `grad-cam`, `captum`, `scikit-learn`, `scipy`, `statsmodels`, `matplotlib`, `seaborn`, `thop`, `PyYAML`, `pandas`, `numpy`, `pillow`).
- `requirements.txt` — Exact `pip freeze` lockfile generated **on the target Cloud NVIDIA GPU host** via `13_Automation/setup_and_verify_model_env.py` (never fabricated off-host).
- `versions.md` — Observed OS, Python, CPU, RAM, GPU model, VRAM, NVIDIA driver, CUDA, cuDNN, and lockfile SHA-256 inventory.
- `verification.md` — Observed synthetic-only forward/backward + Grad-CAM/LayerCAM hook smoke-test log across `MC0001–MC0008` and Tier-3 checkpoint write/read verification.

## Workflow Command (Run on Target Cloud NVIDIA GPU Host)
```bash
python 13_Automation/setup_and_verify_model_env.py --install --capture-lock
```
