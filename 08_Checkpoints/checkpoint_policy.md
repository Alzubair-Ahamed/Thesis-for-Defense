# Checkpoint Naming, State Completeness & Tier-3 Recovery Policy (`STEP-026`)

- **Document:** `08_Checkpoints/checkpoint_policy.md`
- **Status:** **`Draft_Pending_G09`** (`STEP-026`)
- **Governing Authority:** [OS §5.4](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-05), [OS §10.2](../BC_XAI_RESEARCH_OPERATING_SYSTEM.md#os-10), [`12_Documentation/pipeline.md`](../12_Documentation/pipeline.md)

---

## 1. Immutable Naming & Tier-3 Storage Isolation
- **Git Restriction:** All `.pt`, `.pth`, `.ckpt`, `.onnx`, `.safetensors` files are strictly blocked by `.gitignore` and stored in Tier-3 Artifact Storage (`local / Kaggle /kaggle/working/` synced to Private Google Drive / off-host durable storage).
- **Immutable File Naming:** `EXP####_RUN####_epoch{EE:02d}_{role}.pt` (`role in {"best_val_auc", "last", "interrupt_recovery", "diagnostic_smoke"}`). Once written with its SHA-256 recorded in `checkpoint_registry.csv`, an immutable `best` or `last` file is **never overwritten** (`new attempts allocate a fresh RUN####`).

## 2. Mandatory Saved State Dictionary Payload
Every resumable `.pt` checkpoint written by `src/bc_xai/train/trainer.py` MUST atomically serialize (write `.tmp` then `os.replace`):
1. `experiment_id`, `run_id`, `candidate_id`, `epoch`, `stage` (`"stage1_head"` or `"stage2_unfrozen"`), `role`,
2. `model_state_dict`, `optimizer_state_dict`, `scheduler_state_dict`, `scaler_state_dict` (when `AMP` active),
3. `best_val_metric`, `early_stop_counter`, `history`,
4. `rng_states`: `python_random`, `numpy_rng`, `torch_cpu_rng`, `torch_cuda_rng_all`,
5. `effective_config` dict + upstream `release_manifest_sha256` & `code_revision`.

## 3. Interruption Recovery & Exact-Resume Honesty Rule
- On session preemption (e.g., Kaggle `9–12 hr` timeout or Colab disconnect), reload restores weights, optimizer moments, LR scheduler step, AMP scaler scale, epoch/stage, and RNG states.
- **Exact-Resume Disclosure (`OS §5.4`):** Because PyTorch CUDA kernels (`torch.use_deterministic_algorithms(False)` for spatial atomic reductions on `T4` if needed, or AMP non-associative fp16 reductions) can diverge slightly at floating-point ULP precision after process restart, resume parity MUST be classified honestly (`deterministic_within_tolerance` vs `bitwise_exact`) inside `T17` checkpoint manifests — never mislabeled bitwise-identical without observed parity verification.

## 4. Eligibility Guard
- Checkpoints tagged `purpose: diagnostic_smoke` (including `EXP0000_smoke`) are **permanently ineligible** for `G11` model selection and test evaluation.
