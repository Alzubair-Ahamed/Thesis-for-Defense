# Phase-2 Deep Learning Runtime & Cloud NVIDIA GPU Inventory (`STEP-023` / `UD14`)

- **Document:** `environment/model/versions.md`
- **Status:** **`Pending_Cloud_GPU_Observation`** *(Run `python 13_Automation/setup_and_verify_model_env.py --install --capture-lock` on the target Cloud NVIDIA GPU host to populate exact observed values — zero assumed specs.)*
- **Governing Step / Decision:** [STEP-023](../../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-023) | [DEC0013](../../01_Project_Management/decision_log/DEC0013.md) | [DEC0014](../../01_Project_Management/decision_log/DEC0014.md)

---

## 1. Observed Compute Host & Hardware Inventory
| Property | Observed Value |
|---|---|
| **Host Environment** | `Pending_Cloud_GPU_Observation` (Colab / Kaggle Private / Cloud VM) |
| **OS Kernel** | `Pending_Cloud_GPU_Observation` |
| **CPU Model & Cores** | `Pending_Cloud_GPU_Observation` |
| **System RAM** | `Pending_Cloud_GPU_Observation` |
| **GPU Model** | `Pending_Cloud_GPU_Observation` |
| **GPU VRAM** | `Pending_Cloud_GPU_Observation` |
| **NVIDIA Driver** | `Pending_Cloud_GPU_Observation` |
| **CUDA Runtime (`torch.version.cuda`)** | `Pending_Cloud_GPU_Observation` |
| **cuDNN Version (`torch.backends.cudnn.version()`)** | `Pending_Cloud_GPU_Observation` |
| **Python Interpreter** | `Pending_Cloud_GPU_Observation` |
| **Phase-2 Lockfile (`requirements.txt`) SHA-256** | `Pending_Cloud_GPU_Observation` |
| **Phase-1 Lockfile (`../data/requirements.txt`) SHA-256** | `Pending_Cloud_GPU_Observation` (verify unchanged) |

## 2. `UD06` Data Custody Compliance Check
- **Approved for Private Cloud GPU:** Batch A `CC BY` cohorts (`DS0001 MIAS`, `DS0002 DMID`, `DS0003 CMMD`, `DS0005 BMCD`, `DS0006 CDD-CESM LE`).
- **Strict Custody Rule:** Store processed releases (`REL0001`/`REL0002`) strictly in private access-controlled storage (private Google Drive / private cloud volume / private Kaggle dataset) — never public datasets or public buckets.
