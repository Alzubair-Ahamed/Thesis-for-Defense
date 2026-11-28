# Research Pipeline, Storage Tiers, and Lineage Contract

- **Document:** `12_Documentation/pipeline.md`
- **Version / Date:** `v1.0.0` / `2026-11-23`
- **Governing Section:** [OS §2](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-02); [OS §10](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-10); [Blueprint STEP-002](../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-002)

---

## 1. Four-Tier Storage and Privacy Firewall ([OS §10.2](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-10))

| Storage Tier | Allowed Artifact Types | Canonical Locations | Git Policy & Access Control |
|---|---|---|---|
| **Tier 1: Source Control** | Modular Python code (`src/bc_xai/`), unit tests (`tests/`), YAML configs, non-sensitive CSV registries, markdown reports, aggregate metrics, SHA-256 pointers | Git repository synced to `https://github.com/Alzubair-Ahamed/Thesis-for-Defense.git` (`main`) | Tracked in Git; inspect `git status` and `git diff --cached` before every commit |
| **Tier 2: Restricted Medical Data** | Immutable raw mammogram archives/DICOMs (`DS####`), native/verified lesion ROI masks (`LBL####`), private `PatientID` linkage tables, processed image releases (`REL####`), serialized training-only fitted states | `03_Datasets/raw/`, `04_Labels_XAI_Governance/restricted_masks/`, `05_Preprocessing/processed/` (local encrypted/access-controlled disk + off-disk backup) | **Strictly blocked by `.gitignore`**; governed by dataset DUAs (`UD06`) |
| **Tier 3: Research Artifacts** | Trained model checkpoints (`CKPT####`), exported weights (`MODEL####`), full per-image test predictions, raw 2D XAI attribution arrays, bootstrap replicates, private clinical-review plates | `06_Models/weights/`, `08_Checkpoints/*.pt|*.pth|*.onnx`, `09_Evaluation/EVAL*/xai/raw_arrays/` + durable cloud/institutional artifact backup | **Strictly blocked by `.gitignore`**; addressed in Tier-1 registries by immutable path + SHA-256 |
| **Tier 4: Release & Archive** | Immutable release snapshots (`ARCH####`), compiled FYDP thesis & Q1 journal submission PDFs, official portal receipts, lawful public release bundle (`UD24`) | `15_Archive/` (manifests in Git; large bundles in write-once Tier-4 storage) | Public subset released only after license, DUA, and PHI disclosure sign-off (`STEP-046`) |

---

## 2. Cryptographic Data & Artifact Lineage Chain ([OS §2.3](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-02))

```text
Source Portal Archive
  └──> DS#### (03_Datasets/datasets.csv; immutable raw SHA-256 inventory)
         ├──> LBL#### (04_Labels_XAI_Governance/label_registry.csv; verified Benign/Malignant labels & ROI masks)
         ├──> XAIP#### (04_Labels_XAI_Governance/xai_protocol_registry.csv; prospective Grad-CAM & XAI metric contract)
         └──> SPLIT#### (03_Datasets/splits/SPLIT####/manifest.csv; connected-component patient/view/duplicate split)
                └──> PP#### (05_Preprocessing/preprocessing_registry.csv; training-only fitted preprocessing state)
                       └──> REL#### (03_Datasets/releases.csv; immutable prepared dataset release)
                              └──> EXP#### / RUN#### (07_Experiments/experiment_registry.csv)
                                     └──> CKPT#### (08_Checkpoints/checkpoint_registry.csv)
                                            └──> MODEL#### (06_Models/model_registry.csv)
                                                   ├──> EVAL#### (09_Evaluation/evaluation_registry.csv)
                                                   ├──> XAIA#### (09_Evaluation/xai_audit_registry.csv)
                                                   └──> STAT#### (09_Evaluation/statistical_comparisons.csv)
                                                          ├──> FIG#### / TAB#### (10_Figures_Tables/assets.csv)
                                                          ├──> CLAIM#### / WR#### (11_Writing/writing_registry.csv)
                                                          ├──> DEPLOY#### (16_Web_Demo/deployment_registry.csv; conditional S16)
                                                          └──> ARCH#### (15_Archive/archive_manifest.csv)
```

---

## 3. Active Verification Commands

- **Phase-1 Smoke & `.gitignore` Safety Suite (`STEP-002`):**
  ```powershell
  python -m pytest tests/test_step002_smoke.py -v
  ```
- **Canonical Registry & Template Validator:**
  ```powershell
  python 13_Automation/validate_registries.py
  ```
- **Model Training, Diagnostic Smoke & Validation CLI (`STEP-025–031`):**
  ```powershell
  python 13_Automation/run_experiment.py --config <EXP####/config.yaml> --mode diagnostic-smoke|train --release-dir <REL0001|REL0002> --output-dir <runs_dir>
  ```
- **Implemented `src/bc_xai/` Pipeline Modules (`STEP-012–025`):**
  - `src/bc_xai/config_schema.py`: Strict `T15` YAML null, SHA-256, target-layer, and partition non-leakage validator.
  - `src/bc_xai/data/{inventory,qc,split,tcia_fetch,loader}.py`: Intake integrity, DICOM QC, connected-component splitting, and leak-guarded DataLoader.
  - `src/bc_xai/labels/{verify,freeze}.py` & `src/bc_xai/preprocess/{transforms,materialize}.py`: Label/mask audit & `REL####` release builder.
  - `src/bc_xai/models/factory.py`, `src/bc_xai/train/trainer.py`: `MC0001–MC0009` unified factory & two-stage AMP trainer with atomic checkpoint recovery.
  - `src/bc_xai/xai/engine.py`, `src/bc_xai/eval/{metrics,stats}.py`: `XAIP0001` methods/ROAD/Adebayo/localization, `RF09` + Q1 calibration metrics, and patient-clustered bootstrap/DeLong/McNemar/Holm-Bonferroni inference.
