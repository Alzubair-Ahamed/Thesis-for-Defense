# Q1 Classification, Calibration, Statistical & Quantitative XAI Evaluation Protocol (`STEP-024`)

- **Document:** `09_Evaluation/protocol.md`
- **Status:** **`Draft_Pending_UD19_UD20_Ratification`** (Pre-registered prior to `G09` & `G11` freeze)
- **Governing Authority:** [OS §6–§7](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-07), [`XAIP0001`](../04_Labels_XAI_Governance/xai_protocols/XAIP0001.md), [Blueprint STEP-024](../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-024)

---

## 1. Strict Partition & Leakage Custody Rule (`G07` / `G11`)
- During `S10–S11` (`STEP-026–031`), evaluators run **exclusively on `SPLIT0001 val` (`n = 560`)**.
- **`internal_test` (`n = 564`) and all 4 external cohorts (`DS0006`, `DS0005`, `DS0002`, `DS0001`) remain hard-blocked** in `config_schema.py` and `loader.py` until `G11` `freeze.md` ratification (`STEP-032`).
- Every `EVAL####` run emits a **100% evaluated-image coverage ledger** (`scheduled == evaluated + explicit_error_count == 100%`) plus per-image prediction records containing `(ImageID, ComponentID, PatientGroupID, DatasetID, y_true, z_mal_logit, p_raw, p_calibrated)`.

---

## 2. Mandatory Classification Metrics (`RF09`) & Q1 Extensions (`UD19`)
1. **Six Mandatory Report Metrics (`RF09`):** `Accuracy`, `Precision (PPV, Benign=0 / Malignant=1)`, `Recall (Sensitivity / TPR)`, `F1-score`, `AUC-ROC`, `Confusion Matrix (TP, FP, FN, TN)`.
2. **Q1 Medical-AI Extensions:** `Specificity (TNR)`, `PR-AUC (Average Precision vs prevalence baseline)`, `Balanced Accuracy`, `MCC`, **`Specificity @ 90% Sensitivity`**, **`Specificity @ 95% Sensitivity`**, and `Sensitivity @ 90% Specificity`.
3. **Validation-Only Threshold Policy:** Primary decision threshold selected strictly on `SPLIT0001 val` maximizing **Youden's $J = \text{Sensitivity} + \text{Specificity} - 1$**, accompanied by a fixed validation-derived high-sensitivity operating point achieving `val Sensitivity >= 0.95`. Both scalar thresholds freeze at `G11`.
4. **Evaluation Granularity (`P0385` / `RQ1`):** Metrics reported at **image level (`560 val`, `564 internal_test`, etc.)** AND **patient/connected-component level** (mean probability / max-malignancy aggregation over views sharing `ComponentID`), exposing any granularity delta transparently.

---

## 3. Probability Calibration Policy (`UD19`)
- Compute pre-calibration **15-bin Equal-Width `ECE`**, **Brier Score**, and reliability curve bin tables (`bin_conf`, `bin_acc`, `bin_count`).
- Fit single-scalar **Temperature Scaling ($T > 0$)** strictly on validation logits $z_{\text{mal}}$ minimizing negative log-likelihood (`scipy.optimize.minimize` L-BFGS-B / BFGS), freeze $T$ at `G11`, and report both raw and post-$T$ `ECE` and `Brier Score` zero-shot on internal and external test cohorts.

---

## 4. Statistical Inference & Paired Comparisons (`UD20` -> `STAT####`)
1. **Patient/Component-Clustered Bootstrap 95% CIs:** Resample unique `ComponentID` clusters with replacement for **`B = 5,000` replicates (`seed = 20261128`)** so correlated bilateral/multi-view mammograms are always resampled atomically; compute 2.5th/97.5th percentile CIs for `AUC-ROC`, `PR-AUC`, `Sensitivity`, `Specificity`, `F1`, `Accuracy`, `ECE`, and XAI scores.
2. **Paired `AUC-ROC` Hypothesis Test (`DeLong`):** Two-sided **DeLong's test** (implemented via exact structural component placement values in `src/bc_xai/eval/stats.py`) comparing the primary selected model against each benchmark comparator on identical evaluation sets (paired with cluster-bootstrap $\Delta\text{AUC}$ CIs whenever multi-view patient clusters occur).
3. **Paired Decision Comparison (`McNemar`):** Exact binomial / continuity-corrected **McNemar's test** on paired binary predictions at the `G11`-frozen threshold.
4. **Multiple-Comparison Adjustment:** **Holm-Bonferroni** step-down adjusted $p$-values across the full family of pairwise comparisons against the anchor model (`raw p`, `Holm-adjusted p`, and effect sizes reported without omitting non-significant tests).
5. **Subgroup & Failure Taxonomy (`G13`):** Stratified metrics across BI-RADS breast density (`A/B` vs `C/D`, where reported), abnormality (`Mass` vs `Calcification`), view (`CC` vs `MLO`), and acquisition source (`FFDM` internal/external vs `SFM`).

---

## 5. Quantitative XAI & Efficiency Binding (`XAIP0001` / `UD17`)
- Executed via `src/bc_xai/xai/engine.py` strictly against `04_Labels_XAI_Governance/xai_protocols/target_layer_map.yaml`:
  - Methods: `Grad-CAM`, `Grad-CAM++`, `LayerCAM`, `Score-CAM`, `Integrated Gradients (50-step)`, `Guided Backpropagation` (negative sanity check).
  - Metrics: `Deletion AUC` / `Insertion AUC` / `ROAD` (`5%` steps `0–100%`, Gaussian blur `sigma=15` + fixed-seed random control), `Adebayo` 4-stage cascading & independent randomization (`Spearman rho`, `SSIM`, `HOG cosine`, failing edge invariance flag at `rho > 0.30` or `SSIM > 0.50`), post-hoc ROI localization (`PG 0px/15px`, `Delta-PG`, `EBPG`, `IoU/Dice` at `top-10%, top-20%, 0.50`), perturbation stability (`±2%` contrast / `±2 px` shift) & multi-seed stability, plus explicit `Collapsed_ZeroMap` rate.
  - Efficiency profile per `MC####`: trainable/total params, `512x512` GFLOPs/MACs, checkpoint MiB, epoch time (s), and per-image classification-only vs classification+Grad-CAM latency (ms).
