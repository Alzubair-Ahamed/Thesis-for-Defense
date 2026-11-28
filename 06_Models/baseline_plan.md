# Transfer Learning Benchmark Roster & Baseline Architecture Plan (`STEP-022` / `UD13` Candidate)

| Header Field | Value |
|---|---|
| `DocumentID` | `BASELINE_PLAN` |
| `Version / Date` | `v1.0.0` / `2026-11-28` |
| `Step / Gate` | [STEP-022](../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-022) → Feeds `STEP-023–026` & `G09` |
| `Owner` | Alzubair Ahamed (`232-15-591`, Model & XAI Lead) / Md Riyadul Hasan (`232-15-486`, Evaluation Lead) |
| `Governing Inputs` | [scope.md](../01_Project_Management/scope.md) (`RF07`, `O3`); [research_questions.md](../02_Literature/research_questions.md) (`RQ1–RQ4`); [XAIP0001.md](../04_Labels_XAI_Governance/xai_protocols/XAIP0001.md); [REL0001/REL0002](../03_Datasets/releases.csv); [candidates.csv](./candidates.csv); [DEC0013](../01_Project_Management/decision_log/DEC0013.md) |
| `Status` | **`Approved` (`DEC0013` / `UD13` Ratified `2026-11-28`: Option 1 `8`-Model Roster + `MC0002 ResNet50` Primary Baseline + `PyTorch/torchvision/timm`)** |

---

## 1. Explicit Resolution of `Title_defence_evaluation_report.pdf` Architecture Discrepancy (`RF07`)

Across `Title_defence_evaluation_report.pdf`, three different candidate CNN counts appear across sections (`RF07`, preserved transparently since `STEP-001`):

| Report Section (`RF07`) | Listed Architectures | Count | Discrepancy vs Other Sections |
|---|---|---|---|
| **Section 4** (Methodology / Models) | `VGG16`, `ResNet50`, `DenseNet121`, `EfficientNetB0`, `InceptionV3` | **5** | Omits `MobileNetV2` and `Xception` |
| **Section 6, Objective 3** (`O3`) | `VGG16`, `ResNet50`, `DenseNet121`, `EfficientNetB0`, `InceptionV3`, **`MobileNetV2`** | **6** | Adds `MobileNetV2`; omits `Xception` |
| **Section 2** (Literature / Candidate Overview) | Above 6 + **`Xception`** | **7** | Mentions `Xception` in text without formal inclusion in Section 4 / Objective 3 |

### Proposed `UD13` Resolution Strategy
- **Core Report Roster (`MC0001–MC0007`):**
  - **Recommended Default (`Option A — Full 7 Report CNNs + 1 Q1 Modern Baseline = 8 Models`):** Retain all `6` Objective-3 CNNs (`VGG16`, `ResNet50`, `DenseNet121`, `EfficientNetB0`, `InceptionV3`, `MobileNetV2`) **plus** `Xception` (`MC0007`, via `timm` `legacy_xception.tf_in1k`) so every architecture mentioned anywhere in the Title Report is accounted for empirically, **plus** `ConvNeXt-Tiny` (`MC0008`, `torchvision`) to satisfy `G03` Option 1 & `RQ4` (*CNN vs modern inductive bias*). Optionally add `Swin-Tiny` (`MC0009`) if GPU compute budget (`STEP-023 / UD14`) permits.
  - **Lean Alternative (`Option B — 6 Objective-3 CNNs + ConvNeXt-Tiny = 7 Models`):** Run the exact `6` Objective-3 architectures (`MC0001–MC0006`) + `ConvNeXt-Tiny` (`MC0008`), explicitly retiring `Xception` (`MC0007`) as a Section-2-only mention because `torchvision` does not ship `Xception` natively and its TF-style depthwise-separable architecture overlaps conceptually with `MobileNetV2` / `EfficientNetB0`.

---

## 2. Candidate Comparison Against `REL0001/0002` (`512×512`), Grad-CAM Resolution & `RQ1–RQ4`

All frozen releases (`REL0001` baseline and `REL0002` `uint16 CLAHE` ablation, ratified at `G08`) emit **`512×512` aspect-preserved `uint16` PNGs** (`mean/std` normalized as 3-channel ImageNet RGB at dataloader time per `PP0001`).

| MC | Architecture | Library & Weight Tag | License | Params | GFLOPs (`224/299` ref) | Native Input & `512×512` Compatibility | Final Spatial Map (`512×512`) | `LayerCAM` Aux Map (`512×512`) | Key Engineering / XAI Caveats |
|---|---|---|---|---|---|---|---|---|---|
| `MC0001` | **VGG16** | `torchvision` `VGG16_Weights.IMAGENET1K_V1` | `BSD-3-Clause` | `138.36M` | `15.47` (`224`) | `224×224`; compatible via `AdaptiveAvgPool2d((7,7))` | `features[28]` (`32×32`, pre-pool) / `features[30]` (`16×16`) | `features[21]` (`64×64`) | Heavy memory (`~528 MB` FP32); slow web inference; classic mammography comparator (`P0675`) |
| `MC0002` | **ResNet50** | `torchvision` `ResNet50_Weights.IMAGENET1K_V2` | `BSD-3-Clause` | `25.56M` | `4.09` (`224`) | `224×224`; compatible via `AdaptiveAvgPool2d(1)` | `layer4[-1]` (`16×16`) | `layer3[-1]` (`32×32`) | Balanced capacity, strong external transfer (`P0034`, `P0012`), clean `Grad-CAM` hooks |
| `MC0003` | **DenseNet121** | `torchvision` `DenseNet121_Weights.IMAGENET1K_V1` | `BSD-3-Clause` | `7.98M` | `2.83` (`224`) | `224×224`; compatible via `F.adaptive_avg_pool2d(1)` | `features.norm5` (`16×16`) | `features.denseblock3` (`32×32`) | High activation memory from dense concat; benchmarked in `P0810` dense-breast `Delta-PG` |
| `MC0004` | **EfficientNetB0** | `torchvision` `EfficientNet_B0_Weights.IMAGENET1K_V1` | `BSD-3-Clause` | `5.29M` | `0.39` (`224`) | `224×224`; compatible via `AdaptiveAvgPool2d(1)` | `features[8]` (`16×16`) | `features[5]` (`32×32`) | Compact FLOPs (`0.39`); verify `SiLU`/SE gradient stability with `Grad-CAM++` |
| `MC0005` | **InceptionV3** | `torchvision` `Inception_V3_Weights.IMAGENET1K_V1` | `BSD-3-Clause` | `27.16M` | `5.71` (`299`) | `299×299`; compatible at `512×512` with `aux_logits=False` | `Mixed_7c` (`14×14`) | `Mixed_6e` (`30×30`) | **Critical caveat:** Valid convs shrink final map to `14×14` at `512×512`; `training` mode returns `InceptionOutputs` unless `aux_logits=False` (or explicit aux loss); keep `512×512` to avoid breaking `REL0001/0002` invariance |
| `MC0006` | **MobileNetV2** | `torchvision` `MobileNet_V2_Weights.IMAGENET1K_V2` | `BSD-3-Clause` | `3.50M` | `0.30` (`224`) | `224×224`; compatible via `AdaptiveAvgPool2d(1)` | `features[18]` (`16×16`) | `features[13]` (`32×32`) | Lightest architecture (`3.50M`); tests accuracy-vs-efficiency frontier (`RQ1`, `S16` web host) |
| `MC0007` | **Xception** | `timm` `legacy_xception.tf_in1k` | `Apache-2.0` | `22.86M` | `Pending STEP-023` | `299×299`; compatible at `512×512` via global pool | `act4` (`16×16`) | `block11` (`32×32`) | Requires `timm`; TF-origin normalization `mean=[0.5,0.5,0.5], std=[0.5,0.5,0.5]` must be handled cleanly in loader if included (`default_cfg`) |
| `MC0008` | **ConvNeXt-Tiny** | `torchvision` `ConvNeXt_Tiny_Weights.IMAGENET1K_V1` | `BSD-3-Clause` | `28.59M` | `4.46` (`224`) | `224×224`; natively `512×512` compatible (`7×7` depthwise) | `features[7][-1]` (`16×16`) | `features[5][-1]` (`32×32`) | Modern `RQ4` Q1 CNN (`7×7` receptive field, `LayerNorm`); native `(B,C,H,W)` in `torchvision` (no reshape hack needed) |
| `MC0009` | **Swin-Tiny** | `torchvision` `Swin_T_Weights.IMAGENET1K_V1` | `BSD-3-Clause` | `28.29M` | `4.49` (`224`) | `224×224` (`window=7`); dynamic pad at `512×512` | `features[7][-1].norm1` (`16×16`) | `features[5][-1].norm1` (`32×32`) | Outputs `(B,H,W,C)` in `torchvision` requiring `permute(0,3,1,2)` hook for `Grad-CAM`; `window=7` pads `16×16 -> 21×21` at `512px` |

### Why `512×512` (`REL0001/REL0002`) Is Preserved Without Creating a New `REL`
- Every candidate `MC0001–MC0009` accepts `512×512` tensors via global adaptive pooling (`torchvision` / `timm`), keeping the **`G08`-frozen `REL0001` & `REL0002` releases 100% intact** (no dataset re-materialization needed!).
- At `512×512` input, standard stride-32 CNN heads yield **`16×16` (`32 px/cell`)** spatial saliency grids instead of coarse `7×7` (`73 px/cell` at `224×224`), while **`LayerCAM` on stride-16 stages yields `32×32` (`16 px/cell`)**, directly addressing `RQ3` & `RQ4` microcalcification localization sensitivity.

---

## 3. Primary Reference Baseline Architecture Selection (`UD13`)

- **Proposed Primary Reference Baseline:** **`MC0002` (`ResNet50`, `ResNet50_Weights.IMAGENET1K_V2`, `25.56M` params)** *(with `MC0003` `DenseNet121` as compact-medical secondary reference).*
- **Rationale:**
  1. `ResNet50` is present across **all three** sections of the Title Report (`Sec. 2`, `Sec. 4`, `Obj. 3`) and is the dominant reference backbone in our verified `G03` literature core (`P0012`, `P0015`, `P0034`).
  2. `ResNet50_Weights.IMAGENET1K_V2` (`BSD-3-Clause`) avoids `VGG16`'s `138.36M` memory bottleneck during `STEP-026` smoke testing, `STEP-027–029` protocol verification, `Adebayo` cascading randomization, and `50`-step `Integrated Gradients` runs.
  3. Mid-tier `4.09` GFLOPs (`224` ref) / `25.56M` params sit cleanly between compact models (`MobileNetV2 3.50M`, `EfficientNetB0 5.29M`, `DenseNet121 7.98M`) and heavy/modern models (`InceptionV3 27.16M`, `ConvNeXt-Tiny 28.59M`, `VGG16 138.36M`) for paired `DeLong` & `McNemar` comparisons (`STAT####`).

---

## 4. Pretrained Weight Provenance & Downstream Licensing Audit

- **`torchvision` Models (`MC0001–MC0006`, `MC0008`, `MC0009`):** Official PyTorch `torchvision.models` weights carry the **`BSD-3-Clause`** license, permitting academic research, thesis/paper archival (`UD24`), and hosted defense web demonstrations (`UD25–UD28`) with copyright/disclaimer retention.
- **`timm` `Xception` (`MC0007`, if adopted):** `timm` codebase and `legacy_xception.tf_in1k` weights on Hugging Face (`timm/legacy_xception.tf_in1k`) carry **`Apache-2.0`**, likewise permitting research, archival, and non-clinical demonstration.
- **Zero Silent Downloads Policy:** No pretrained weight files are downloaded at `STEP-022`. Approved weights download exclusively inside Phase-2 setup (`STEP-023`) into the Tier-3 artifact cache with exact SHA-256 checksums recorded.

---

## 5. Pending Human Ratification (`UD13` / `DEC0013`)

Before closing `STEP-022` and starting `STEP-023` (`environment/model/`), Model Lead (**Alzubair Ahamed**) and Supervisor (**Israt Jahan**) must confirm:
1. **Architecture Roster (`RF07` + Q1 Modern Baselines):** Option A (`MC0001–MC0008` = 7 report CNNs + `ConvNeXt-Tiny`, ± `MC0009` `Swin-Tiny`) vs Option B (`MC0001–MC0006` + `MC0008` = 6 Obj. 3 CNNs + `ConvNeXt-Tiny`, retiring `Xception`).
2. **Primary Reference Baseline:** `MC0002` (`ResNet50`) vs `MC0003` (`DenseNet121`).
3. **Framework Choice (feeding `STEP-023`):** `PyTorch + torchvision` (+ `timm` if `Xception` or extra baselines included) vs `TensorFlow/Keras`.
