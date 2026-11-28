# Phase-2 Runtime & Architecture Smoke Verification Log (`STEP-023`)

- **Document:** `environment/model/verification.md`
- **Verification Date:** `2026-11-29` (`Kaggle smoketest3`) & `2026-11-28` (`Colab T4`)
- **Primary Evidence Source:** Kaggle Notebook `riyadhasan99/smoketest3` (`scriptVersionId=375438986`, `smoketest3.log`) + downloaded `results.zip` (`EXP0000_smoke_interrupt.pt`, `282,602,675` bytes)

---

## 1. Verified Data Integrity (`REL0001`, Zero Test/External Access)
- **Mount Path (Kaggle):** `/kaggle/input/datasets/riyadhasan99/rel0001/REL0001`
- **`manifest.csv` SHA-256 Verified:** `11a439a22654b70c73933348cbcb98ed5f5bf8dca6cd7b104e4f40faed0bbe65`
- **Partition Guard Check:** `train = 64`, `val = 32` (`0` internal_test / external scans accessed), batch tensor `(8, 3, 512, 512) torch.float32`, ImageNet-normalized range `[-2.12, 2.62]`.

---

## 2. Observed `512x512` Multi-Architecture Forward/Backward/Grad-CAM & Peak VRAM (`bs = 4`, Kaggle `Tesla T4`)

| Candidate | Architecture | Output Shape | Loss (`init`) | Grad-CAM Max (`init`) | Peak VRAM (`bs = 4`, MiB) | Status |
|---|---|---|---|---|---|---|
| `MC0001` | `VGG16` (`features[-2]`) | `(4, 1)` | `0.6642` | `1.0000` | `2976.2` | **PASS** |
| `MC0002` | `ResNet50` (`layer4[-1]`) | `(4, 1)` | `0.7244` | `1.0000` | `3260.9` | **PASS** |
| `MC0003` | `DenseNet121` (`features.norm5`) | `(4, 1)` | `0.6922` | `0.0000` *(random-init ReLU collapse)* | `3274.5` | **PASS** *(pretrain check in `STEP-026`)* |
| `MC0004` | `EfficientNetB0` (`features[-1]`) | `(4, 1)` | `0.7032` | `0.0000` *(random-init ReLU collapse)* | `2539.1` | **PASS** *(pretrain check in `STEP-026`)* |
| `MC0005` | `InceptionV3` (`Mixed_7c`, `aux_logits=False`) | `(4, 1)` | `0.6769` | `1.0000` | `1771.5` | **PASS** |
| `MC0006` | `MobileNetV2` (`features[-1]`) | `(4, 1)` | `0.7085` | `1.0000` | `2057.2` | **PASS** |
| `MC0007` | `Xception` (`timm legacy_xception`, `act4`) | `(4, 1)` | `0.6863` | `1.0000` | `3353.1` | **PASS** |
| `MC0008` | `ConvNeXt-Tiny` (`features[-1]`) | `(4, 1)` | `0.7712` | `1.0000` | `3192.7` | **PASS** |
| `MC0009` | `Swin-Tiny` (`features[-1][-1].norm1` + permute) | `(4, 1)` | `0.6386` | `1.0000` | `3188.1` | **PASS** |

- **Observation (`XAIP0001 §4` Relevance):** Every model fits within `<= 3,353.1 MiB` (`< 22%` of single `Tesla T4` `15,360 MiB` VRAM at `bs = 4`, leaving plenty of headroom for `bs = 16` + `AMP fp16`). Random Gaussian initialization triggered `cam_max = 0.0000` on `DenseNet121` / `EfficientNetB0` in Kaggle (`and InceptionV3` in Colab), confirming the importance of `XAIP0001 §4`'s explicit `Collapsed_ZeroMap` flag and verifying non-zero Grad-CAM on pretrained `IMAGENET1K` checkpoints in `STEP-026`.

---

## 3. End-to-End Checkpoint Interruption/Reload & Smoke XAI Verbatim Excerpt (`smoketest3.log`)
```text
96.8s 45 [OK] Epoch 1 train_loss=0.6946 | Saved interrupt ckpt SHA-256=ca760b4bf7cf0396
100.8s 46 [OK] Resumed Epoch 2 train_loss=0.6141 (checksum verified!)
106.4s 47 [OK] Smoke Val AUROC (n=32, pos=16): 0.6328
107.0s 48 [PASS SMOKE XAI] cam_range=[0.000,1.000], p_orig=0.5146->p_mask20=0.4660, Adebayo_rho=0.5545, Synthetic_PG=1
```
*(Comparable Google Colab `Tesla T4` smoke run also passed cleanly: `Epoch 1 loss=0.6915 -> Drive backup 955cde0afb762b89 -> Epoch 2 loss=0.6187`, `Val AUROC=0.6680`, `p_orig=0.5300 -> p_del20=0.4852`, `Adebayo_rho=0.4276`, `Synthetic_PG=1`.)*
