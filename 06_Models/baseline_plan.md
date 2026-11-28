# Candidate CNN Architecture Roster & Target-Layer Plan (`STEP-022` / `UD13` Draft)

- **Document:** `06_Models/baseline_plan.md`
- **Status:** **`Draft_Pending_UD13`** (Documentation only — awaits Owner/Supervisor ratification of [`DEC0013`](../01_Project_Management/decision_log/DEC0013.md) and [`UD14` Phase-2](../01_Project_Management/decision_log/DEC0014.md))
- **Governing Authority:** [OS §5.1](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-05), [Blueprint STEP-022](../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-022), [`G03` Option 1 (`RQ1–RQ4`)](../02_Literature/research_questions.md), [`XAIP0001`](../04_Labels_XAI_Governance/xai_protocols/XAIP0001.md)
- **Frozen Input Releases:** [`REL0001`](../03_Datasets/releases.csv) (`PP0001` baseline `512x512`) and [`REL0002`](../03_Datasets/releases.csv) (`PP0002` `uint16 CLAHE` `512x512`)

---

## 1. Resolution of Report Architecture Discrepancy (`RF07`)

`Title_defence_evaluation_report.pdf` enumerates conflicting model counts across sections:
- **Sec. 1 (p. 2) & Sec. 4 (p. 8):** `5` models — `VGG16`, `ResNet50`, `DenseNet121`, `EfficientNet` (`EfficientNetB0` in Sec. 4), `InceptionV3`.
- **Sec. 6 Objective 3 (`O3`, p. 8):** `6` models — adds **`MobileNetV2`**.
- **Sec. 2 (p. 5):** `7` models — adds **`Xception`** (alongside `MobileNetV2`).
- **Ratified `G03` Q1 Strategy (`RESEARCH_QUESTIONS` `RQ1` & `RQ4`, `OS §5.1`):** Recommends anchoring the benchmark on the full **Objective 3 (`6` CNNs)** *(optionally + `Xception`)* **plus `1–2` modern Q1 baselines** (`ConvNeXt-Tiny` and/or `Swin-Tiny`) so comparisons are contemporary for Q1 medical imaging review without breaking traceability to `O3`.

| Candidate | Architecture | In `RF07` (`S1/S2/S4/O3`) | Library / Default Pretrained Tag | Params (`ImageNet-1K`) | Ref. FLOPs (`@Native`) | Primary `Grad-CAM` Grid `@512x512` |
|---|---|---|---|---|---|---|
| `MC0001` | **VGG16** | All (`5/7/5/6`) | `torchvision` (`IMAGENET1K_V1`) | `138.36M` | `15.47 GFLOPs` `@224` | `16x16` (`features[-2]`/`[-1]`) |
| `MC0002` | **ResNet50** | All (`5/7/5/6`) | `torchvision` (`IMAGENET1K_V2`) | `25.56M` | `4.09 GFLOPs` `@224` | `16x16` (`layer4[-1]`) |
| `MC0003` | **DenseNet121** | All (`5/7/5/6`) | `torchvision` (`IMAGENET1K_V1`) | `7.98M` | `2.83 GFLOPs` `@224` | `16x16` (`features.denseblock4`/`norm5`) |
| `MC0004` | **EfficientNet-B0** | All (`S1/S2`: unqual.; `S4/O3`: `B0`) | `torchvision` (`IMAGENET1K_V1`) | `5.29M` | `0.39 GFLOPs` `@224` | `16x16` (`features[-1]`) |
| `MC0005` | **InceptionV3** | All (`5/7/5/6`) | `torchvision` (`IMAGENET1K_V1`) | `27.16M` | `5.71 GFLOPs` `@299` | `14x14` (`Mixed_7c` `@512`) / `8x8` `@299` |
| `MC0006` | **MobileNetV2** | `S2` & **`O3`** (`6`-set) | `torchvision` (`IMAGENET1K_V2`) | `3.50M` | `0.30 GFLOPs` `@224` | `16x16` (`features[-1]`) |
| `MC0007` | **Xception** | `S2` only (`7`-set) | `timm` (`legacy_xception.tf_in1k`) | `22.86M` | `8.40 GMACs` `@299` | `16x16` (`act4`/`conv4`) |
| `MC0008` | **ConvNeXt-Tiny** | Modern Q1 CNN (`Option 1 G03`) | `torchvision` (`IMAGENET1K_V1`) | `28.59M` | `4.46 GFLOPs` `@224` | `16x16` (`features[-1]`) |
| `MC0009` | **Swin-Tiny** | Modern Q1 ViT (`Option 1 G03`) | `torchvision` (`IMAGENET1K_V1`) | `28.29M` | `4.49 GFLOPs` `@224` | `16x16` (`features[-1][-1].norm1` + permute) |

---

## 2. Geometry & XAI Target-Layer Compatibility on `REL0001` (`512x512`)

1. **Higher Spatial Grid Resolution Advantage:** At our `G08`-frozen `512x512` input (`REL0001`/`REL0002`), final stride-32 blocks yield a **`16x16` CAM grid** (`~4x` finer spatial cells than `7x7` at `224x224`), while **`LayerCAM`** penultimate stride-16 stages (`layer3`, `denseblock3`, `Mixed_6e`) reach **`32x32`**, directly addressing `GAP0001` (`P0016`'s `<=11.5%` PG collapse at `224x224`).
2. **InceptionV3 Resolution Policy (`OS §5.1`):** Torchvision's `InceptionV3` expects `299x299` natively (`aux_logits=True` fails or mis-pools on small `224x224` tensors, whereas `AdaptiveAvgPool2d((1,1))` allows evaluation/training at `512x512` if verified cleanly in `STEP-023`, OR deterministic GPU bilinear resize `512 -> 299` inside the `InceptionV3` forward wrapper cleanly disclosed as a resolution sensitivity check). We propose confirming **`512x512` unified input** (`aux_logits=False` cleanly documented) during `STEP-023` smoke verification so **zero new `REL####` dataset materialization** is needed and all architectures see identical `512x512` mammogram detail.
3. **Swin-Tiny (`MC0009`) Note:** `torchvision.models.swin_t` supports dynamic arbitrary resolutions (including `512x512`), returning `[B, H, W, C]` prior to classification head; [`target_layer_map.yaml`](../04_Labels_XAI_Governance/xai_protocols/target_layer_map.yaml) binds `.permute(0, 3, 1, 2)` dynamically so zero `7x7` hardcode crash occurs.

---

## 3. Framework Selection & Recommended `UD13` Options

- **Recommended Framework (`UD13` / `UD14` Unified):** **`PyTorch` + `torchvision` + `timm`** (BSD-3-Clause & Apache-2.0). Reasons: native `XAIP0001` PyTorch hook support (`Grad-CAM`, `Grad-CAM++`, `LayerCAM`, `Score-CAM`, `Captum IG`, deterministic Adebayo weight randomization), exact uniform handling of all `9` candidates (including `Xception` via `timm`), and reproducible CUDA determinism controls.
- **Recommended Primary Reference Baseline:** **`ResNet50` (`MC0002`, `IMAGENET1K_V2`)** or **`DenseNet121` (`MC0003`)** (`ResNet50` is the most universally comparable benchmark anchor across `P0012, P0015, P0034`, while `DenseNet121` tests compact CheXNet-style medical inductive bias).
- **Recommended Architecture Roster Options for Owner/Supervisor Decision (`DEC0013`):**
  - **Option A (`8 Models — Recommended Q1 Complete Roster`):** All `6` Objective-3 CNNs (`VGG16`, `ResNet50`, `DenseNet121`, `EfficientNetB0`, `InceptionV3`, `MobileNetV2`) + **`ConvNeXt-Tiny`** + **`Swin-Tiny`** *(plus optional `Xception` if Sec. 2 parity desired -> `9` models)*.
  - **Option B (`7 Models — Report Full Set + 1 Modern Q1 CNN`):** All `7` Sec. 2 CNNs (`MC0001–MC0007`) + `ConvNeXt-Tiny` (`MC0008`).
  - **Option C (`6 Models — Strict O3 Core Only`):** `MC0001–MC0006` without `Xception` or modern baselines *(weaker `RQ1`/`RQ4` vs `Option 1 G03`)*.

---

## 4. Pre-Check Advisory for `STEP-023` (`UD14` Compute Host Lock)

Live hardware audit of this Windows 11 workstation (`2026-11-28`):
- **CPU:** `4` physical / `8` logical cores (`Intel64 Family 6 Model 140`)
- **System RAM:** **`7.80 GB`** total (`~0.96 GB` free under IDE load)
- **GPU:** **None (`nvidia-smi not found`)** — no local CUDA GPU.
- **Implication:** Multi-seed `512x512` transfer learning across `5,709` mammograms (`train=2,614`) and `8–9` architectures requires a CUDA GPU host (`>=12–16 GB VRAM`, e.g., Google Colab Pro/Free `T4`, Kaggle `P100/2xT4`, or institutional GPU workstation). All five `v1.2.0` Batch A cohorts (`DS0001–0003, DS0005–0006`) are `CC BY 2.0/4.0` (`DEC0006`), permitting private cloud/Colab/Kaggle processing without Tier-B DUA violations (`do not train on Batch B unless authorized`). Therefore **`environment/model/`** should target our verified **`PyTorch + torchvision + timm + captum` CUDA runtime spec** once the Owner confirms `UD14` compute target.
