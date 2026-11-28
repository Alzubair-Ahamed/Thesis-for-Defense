# Phase-2 Runtime Hardware, CUDA, and Package Inventory (`STEP-023`)

- **Document:** `environment/model/versions.md`
- **Date:** `2026-11-29`
- **Status:** `Observed_Verified_Pending_UD14_Phase2_Signoff`
- **Requirement Lockfile:** [`environment/model/requirements.txt`](./requirements.txt)
- **Phase-1 Preservation:** [`environment/data/requirements.txt`](../data/requirements.txt) remains untouched (`Windows 11`, `Python 3.14.10`, CPU-only data/QC/split/preprocessing lock).

---

## 1. Live Observed GPU Hosts (`UD06` DUA Compliant — Batch A `CC BY 2.0/4.0` Cohorts)

| Property | Primary Compute (`Kaggle GPU T4 x2`, `smoketest3`) | Fallback Compute (`Google Colab Tesla T4`) | Local Workstation (`Phase-1 Data Only`) |
|---|---|---|---|
| **OS / Kernel** | `Linux-6.18.55+-x86_64-with-glibc2.39` | `Linux-6.6.159+-x86_64-with-glibc2.39` | `Windows-11-10.0.26300-SP0` (AMD64) |
| **Python Runtime** | `3.13.16` | `3.13.16` | `3.14.10` (`.venv`) |
| **GPU(s)** | `2 x NVIDIA Tesla T4` (`15,360 MiB` each = `30,720 MiB`) | `1 x NVIDIA Tesla T4` (`15,360 MiB`) | None (`nvidia-smi not found`, `7.80 GB` RAM) |
| **NVIDIA Driver** | `580.178.04` | `580.82.07` | N/A |
| **CUDA / cuDNN** | `CUDA 13.0` / `cuDNN 92700` | `CUDA 13.0` / `cuDNN 92800` | N/A |
| **PyTorch** | `2.11.0+cu130` | `2.14.1+cu130` | Not installed (by `OS §10.3` design) |
| **Torchvision** | `0.26.0+cu130` | `0.29.1+cu130` | Not installed |
| **timm** | `1.0.30` | `1.0.31` | Not installed |
| **captum** | `0.9.0` | `0.9.0` | Not installed |
| **pytorch_grad_cam (`grad-cam`)** | Installed & verified (`v` to be dumped via `metadata.version`) | Installed & verified | Not installed |
| **statsmodels** | `0.15.0` | `0.15.0` | Not installed |
| **scipy / scikit-learn** | `1.16.3` / `1.6.1` | `1.16.3` / `1.6.1` | `1.18.1` / `1.9.1` |
| **OpenCV (`cv2`)** | `4.14.0` | `4.14.0` | `5.0.0.93` |

## 2. Dataset DUA Host Compliance (`DEC0006` / `UD06`)
- All `5` active `SPLIT0001` cohorts inside `REL0001` & `REL0002` (`DS0001 MIAS CC BY 2.0 UK`, `DS0002 DMID CC BY 4.0`, `DS0003 CMMD CC BY 4.0`, `DS0005 BMCD CC BY 4.0`, `DS0006 CDD-CESM LE CC BY 4.0`) are open-attribution `CC BY` cohorts cleared for private authenticated cloud GPU compute (`Kaggle Private Dataset`, `Google Drive Restricted`).
- Credentialed/restricted Batch B cohorts (`VinDr-Mammo`, `INbreast`, `EMBED`) remain strictly excluded.
