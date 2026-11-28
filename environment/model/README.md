# Phase-2 Deep Learning, XAI & Statistical Runtime (`environment/model/`)

- **TemplateID:** `T01` (`readme.md`)
- **Folder:** `environment/model/`
- **Owner:** Alzubair Ahamed (`232-15-591`, Model/XAI Lead) & Md Riyadul Hasan (`232-15-486`, Evaluation Lead)
- **Governing Section:** [OS §10.3](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-10); [Blueprint STEP-023](../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-023)
- **Decision Status:** `Draft_Pending_UD14_Phase2_Ratification` (based on verified live Kaggle `2x Tesla T4` & Colab `Tesla T4` diagnostic runs; preserves Phase-1 `environment/data/` untouched).

## Contents
- `requirements.txt`: Phase-2 runtime dependency specification for Kaggle / Colab GPU execution (`PyTorch`, `torchvision`, `timm`, `grad-cam`, `captum`, `statsmodels`, `scipy`, `scikit-learn`, `opencv-python`, `PyYAML`).
- `versions.md`: Exact observed hardware, driver, CUDA, cuDNN, OS, Python, and package versions captured from `smoketest3` (`Kaggle 2x Tesla T4`) and Colab `Tesla T4`.
- `verification.md`: Executed 9-architecture `512x512` VRAM/Grad-CAM checks, `REL0001` manifest SHA-256 verification, and checkpoint interrupt/reload verification output.
