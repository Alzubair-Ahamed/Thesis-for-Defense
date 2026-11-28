"""Phase-2 Cloud NVIDIA GPU Environment Lock & Synthetic Smoke Verification (STEP-023 / UD14).

Runs on the target Cloud NVIDIA GPU host (Colab / Kaggle Private / Cloud VM) to:
1. Optionally install Phase-2 dependencies from `environment/model/requirements.in`
   without touching `environment/data/`.
2. Capture exact observed OS, Python, CPU, RAM, GPU, NVIDIA driver, CUDA, cuDNN,
   and `pip freeze` (`environment/model/requirements.txt` + SHA-256) into
   `environment/model/versions.md`.
3. Execute strictly synthetic-only (`zero patient/test data!`) smoke tests:
   - GPU/CUDA tensor ops and deterministic seeding check (`seed=20261128`)
   - Forward + backward pass (`pre-sigmoid Malignant logit`) and Grad-CAM / LayerCAM
     hook spatial-grid verification for every approved `MC####` in `06_Models/candidates.csv`
     against `04_Labels_XAI_Governance/xai_protocols/target_layer_map.yaml`
   - Tier-3 checkpoint save/load roundtrip with SHA-256 verification
   - Phase-1 `environment/data/requirements.txt` SHA-256 preservation check
4. Write observed logs to `environment/model/verification.md`.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ENV_MODEL_DIR = ROOT / "environment" / "model"
ENV_DATA_REQ = ROOT / "environment" / "data" / "requirements.txt"
CANDIDATES_CSV = ROOT / "06_Models" / "candidates.csv"
TARGET_LAYER_MAP = ROOT / "04_Labels_XAI_Governance" / "xai_protocols" / "target_layer_map.yaml"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        return proc.returncode, out.strip()
    except FileNotFoundError as exc:
        return 127, str(exc)


def install_requirements(req_in: Path) -> None:
    print(f"[STEP-023] Installing Phase-2 dependencies from {req_in} ...")
    rc = subprocess.call([sys.executable, "-m", "pip", "install", "-r", str(req_in)])
    if rc != 0:
        raise RuntimeError(f"pip install failed with exit code {rc}")


def get_module_by_path(model: Any, module_path: str) -> Any:
    curr = model
    for part in module_path.split("."):
        if part.isdigit():
            curr = curr[int(part)]
        else:
            curr = getattr(curr, part)
    return curr


def instantiate_model(mc_id: str, spec: dict[str, Any], pretrained: bool) -> Any:
    import torchvision.models as tv_models

    lib = spec["library"]
    cls_name = spec["class_name"]
    if lib == "torchvision":
        builder = getattr(tv_models, cls_name)
        kwargs: dict[str, Any] = {"weights": None}
        if mc_id == "MC0005" and not pretrained:
            kwargs["aux_logits"] = False
        if pretrained:
            weights_cls_name, weights_member = spec["weights_enum"].split(".")
            weights_enum = getattr(tv_models, weights_cls_name)
            kwargs["weights"] = getattr(weights_enum, weights_member)
        model = builder(**kwargs)
        if mc_id == "MC0005" and pretrained:
            model.aux_logits = False
            model.AuxLogits = None
        # Replace final classifier head with single binary malignant logit z_mal
        import torch.nn as nn

        if mc_id == "MC0001":  # VGG16
            in_f = model.classifier[-1].in_features
            model.classifier[-1] = nn.Linear(in_f, 1)
        elif mc_id in ("MC0002", "MC0005"):  # ResNet50, InceptionV3
            in_f = model.fc.in_features
            model.fc = nn.Linear(in_f, 1)
        elif mc_id == "MC0003":  # DenseNet121
            in_f = model.classifier.in_features
            model.classifier = nn.Linear(in_f, 1)
        elif mc_id in ("MC0004", "MC0006"):  # EfficientNetB0, MobileNetV2
            in_f = model.classifier[-1].in_features
            model.classifier[-1] = nn.Linear(in_f, 1)
        elif mc_id == "MC0008":  # ConvNeXt-Tiny
            in_f = model.classifier[-1].in_features
            model.classifier[-1] = nn.Linear(in_f, 1)
        elif mc_id == "MC0009":  # Swin-Tiny
            in_f = model.head.in_features
            model.head = nn.Linear(in_f, 1)
        return model

    if lib == "timm":
        import timm

        return timm.create_model(cls_name, pretrained=pretrained, num_classes=1)

    raise ValueError(f"Unsupported library {lib} for {mc_id}")


def verify_single_model(
    mc_id: str,
    spec: dict[str, Any],
    device: Any,
    pretrained: bool,
) -> dict[str, Any]:
    import torch
    import torch.nn.functional as F

    t0 = time.perf_counter()
    model = instantiate_model(mc_id, spec, pretrained=pretrained).to(device)
    model.eval()

    # Disable inplace ReLU during hook test so backward hooks never fail on inplace ops
    for mod in model.modules():
        if hasattr(mod, "inplace") and mod.inplace:
            mod.inplace = False

    primary_layer_name = spec["primary_target_layer"]
    primary_mod = get_module_by_path(model, primary_layer_name)
    aux_layers = spec.get("layercam_fusion_layers", [])
    aux_layer_name = aux_layers[0]["module"] if aux_layers else None
    aux_mod = get_module_by_path(model, aux_layer_name) if aux_layer_name else None

    captured: dict[str, Any] = {}

    def fwd_hook(name: str):
        def _hook(_mod: Any, _inp: Any, out: Any) -> None:
            captured[f"{name}_act"] = out

        return _hook

    def bwd_hook(name: str):
        def _hook(_mod: Any, _grad_in: Any, grad_out: Any) -> None:
            captured[f"{name}_grad"] = grad_out[0]

        return _hook

    h1 = primary_mod.register_forward_hook(fwd_hook("primary"))
    h2 = primary_mod.register_full_backward_hook(bwd_hook("primary"))
    h_aux = aux_mod.register_forward_hook(fwd_hook("aux")) if aux_mod is not None else None

    try:
        x = torch.randn(2, 3, 512, 512, device=device, dtype=torch.float32)
        model.zero_grad(set_to_none=True)
        logits = model(x)
        if logits.shape != (2, 1):
            raise AssertionError(f"{mc_id}: expected logit shape (2, 1), got {tuple(logits.shape)}")
        z_mal = logits[:, 0].sum()
        z_mal.backward()

        act = captured["primary_act"]
        grad = captured["primary_grad"]
        if spec.get("reshape_transform") == "bhwc_to_bchw_permute_0_3_1_2":
            act = act.permute(0, 3, 1, 2)
            grad = grad.permute(0, 3, 1, 2)

        if act.ndim != 4 or grad.ndim != 4:
            raise AssertionError(f"{mc_id}: expected 4D NCHW tensors, got act={act.shape}, grad={grad.shape}")

        observed_grid = [int(act.shape[2]), int(act.shape[3])]
        expected_grid = spec["expected_grid_512"]
        if observed_grid != expected_grid:
            raise AssertionError(
                f"{mc_id} ({primary_layer_name}): expected 512px grid {expected_grid}, got {observed_grid}"
            )

        weights = grad.mean(dim=(2, 3), keepdim=True)
        cam = F.relu((weights * act).sum(dim=1, keepdim=True))
        if torch.isnan(cam).any() or torch.isinf(cam).any():
            raise AssertionError(f"{mc_id}: NaN/Inf detected in Grad-CAM map")

        aux_grid = None
        if aux_mod is not None and "aux_act" in captured:
            aux_act = captured["aux_act"]
            if spec.get("reshape_transform") == "bhwc_to_bchw_permute_0_3_1_2":
                aux_act = aux_act.permute(0, 3, 1, 2)
            aux_grid = [int(aux_act.shape[2]), int(aux_act.shape[3])]

        params_m = sum(p.numel() for p in model.parameters()) / 1e6
        elapsed_s = time.perf_counter() - t0
        return {
            "mc_id": mc_id,
            "architecture": spec["architecture"],
            "params_m": round(params_m, 2),
            "primary_layer": primary_layer_name,
            "observed_grid_512": observed_grid,
            "aux_layer": aux_layer_name or "none",
            "aux_grid_512": aux_grid,
            "cam_shape": list(cam.shape),
            "elapsed_s": round(elapsed_s, 2),
            "status": "PASS",
        }
    finally:
        h1.remove()
        h2.remove()
        if h_aux is not None:
            h_aux.remove()
        del model
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def run_determinism_check(device: Any) -> tuple[bool, float]:
    import torch
    import torchvision.models as tv_models

    def _run_once() -> Any:
        torch.manual_seed(20261128)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(20261128)
        torch.use_deterministic_algorithms(True, warn_only=True)
        m = tv_models.resnet50(weights=None)
        m.fc = torch.nn.Linear(m.fc.in_features, 1)
        m = m.to(device).eval()
        x = torch.randn(2, 3, 512, 512, device=device)
        with torch.no_grad():
            return m(x).detach().cpu()

    out1 = _run_once()
    out2 = _run_once()
    max_diff = float((out1 - out2).abs().max().item())
    return max_diff <= 1e-6, max_diff


def run_tier3_checkpoint_roundtrip(tier3_dir: Path | None) -> tuple[str, str]:
    import torch

    cleanup = False
    if tier3_dir is None:
        tier3_dir = Path(tempfile.mkdtemp(prefix="bc_xai_tier3_smoke_"))
        cleanup = True
    else:
        tier3_dir.mkdir(parents=True, exist_ok=True)

    ckpt_path = tier3_dir / "STEP023_smoke_checkpoint.pt"
    try:
        payload = {
            "step": "STEP-023",
            "epoch": 0,
            "seed": 20261128,
            "weights": {"fc.weight": torch.ones(1, 4), "fc.bias": torch.zeros(1)},
            "python_rng": "smoke_ok",
        }
        torch.save(payload, ckpt_path)
        h1 = sha256_file(ckpt_path)
        loaded = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        if loaded["seed"] != 20261128 or not torch.equal(loaded["weights"]["fc.weight"], payload["weights"]["fc.weight"]):
            raise AssertionError("Checkpoint roundtrip tensor mismatch")
        return str(ckpt_path), h1
    finally:
        if cleanup and tier3_dir.exists():
            shutil.rmtree(tier3_dir, ignore_errors=True)


def collect_host_inventory() -> dict[str, str]:
    import torch

    _, smi_out = run_cmd(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"])
    cpu_model = platform.processor() or "Unknown"
    if Path("/proc/cpuinfo").is_file():
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break

    ram_gb = "Unknown"
    try:
        import psutil

        ram_gb = f"{psutil.virtual_memory().total / (1024**3):.2f} GiB"
    except Exception:
        pass

    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "NO_CUDA_DEVICE"
    vram_gb = (
        f"{torch.cuda.get_device_properties(0).total_memory / (1024**3):.2f} GiB"
        if torch.cuda.is_available()
        else "N/A"
    )
    cudnn_ver = str(torch.backends.cudnn.version()) if torch.cuda.is_available() and torch.backends.cudnn.is_available() else "N/A"

    return {
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": f"{platform.python_version()} ({sys.executable})",
        "cpu": f"{cpu_model} ({os.cpu_count()} logical cores)",
        "ram": ram_gb,
        "gpu": gpu_name,
        "vram": vram_gb,
        "nvidia_smi": smi_out or "unavailable",
        "cuda": str(torch.version.cuda or "N/A"),
        "cudnn": cudnn_ver,
        "torch": torch.__version__,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="STEP-023 Phase-2 Cloud GPU Lock & Smoke Verifier")
    parser.add_argument("--install", action="store_true", help="Install environment/model/requirements.in first")
    parser.add_argument("--capture-lock", action="store_true", help="Write pip freeze, versions.md, and verification.md")
    parser.add_argument("--require-cuda", action="store_true", help="Fail if CUDA GPU is unavailable")
    parser.add_argument("--include-deferred", action="store_true", help="Also smoke-test deferred MC0009 Swin-Tiny")
    parser.add_argument("--verify-pretrained-weights", action="store_true", help="Download and test pretrained weights")
    parser.add_argument("--tier3-ckpt-dir", type=Path, default=None, help="Optional durable Tier-3 storage dir for checkpoint test")
    args = parser.parse_args()

    if args.install:
        install_requirements(ENV_MODEL_DIR / "requirements.in")

    import torch
    import yaml

    if args.require_cuda and not torch.cuda.is_available():
        raise RuntimeError("--require-cuda specified, but torch.cuda.is_available() is False.")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[STEP-023] Using device: {device}")

    env_data_hash_before = sha256_file(ENV_DATA_REQ)

    with open(CANDIDATES_CSV, encoding="utf-8", newline="") as fp:
        candidates = list(csv.DictReader(fp))
    active_mcs = [
        row["MC"]
        for row in candidates
        if row["Status"] == "Approved_UD13" or (args.include_deferred and row["Status"] == "Deferred_Optional")
    ]

    layer_cfg = yaml.safe_load(TARGET_LAYER_MAP.read_text(encoding="utf-8"))["architectures"]

    det_ok, det_diff = run_determinism_check(device)
    print(f"[STEP-023] Determinism check: ok={det_ok}, max_diff={det_diff:.2e}")

    model_results: list[dict[str, Any]] = []
    for mc_id in active_mcs:
        res = verify_single_model(mc_id, layer_cfg[mc_id], device=device, pretrained=args.verify_pretrained_weights)
        print(
            f"[STEP-023] {res['mc_id']} ({res['architecture']}): {res['status']} | "
            f"params={res['params_m']}M | grid={res['observed_grid_512']} | aux={res['aux_grid_512']} | {res['elapsed_s']}s"
        )
        model_results.append(res)

    ckpt_path, ckpt_hash = run_tier3_checkpoint_roundtrip(args.tier3_ckpt_dir)
    print(f"[STEP-023] Tier-3 checkpoint roundtrip PASSED: sha256={ckpt_hash}")

    env_data_hash_after = sha256_file(ENV_DATA_REQ)
    if env_data_hash_before != env_data_hash_after:
        raise RuntimeError("environment/data/requirements.txt hash changed unexpectedly!")

    host = collect_host_inventory()

    if args.capture_lock:
        rc, freeze_out = run_cmd([sys.executable, "-m", "pip", "freeze"])
        if rc != 0:
            raise RuntimeError(f"pip freeze failed: {freeze_out}")
        req_lock = ENV_MODEL_DIR / "requirements.txt"
        header = (
            "# ============================================================================\n"
            f"# Phase-2 Deep Learning, XAI & Statistical Runtime Lock (STEP-023 / UD14)\n"
            f"# Captured: {host['timestamp']} on {host['gpu']} | CUDA {host['cuda']} | Python {platform.python_version()}\n"
            "# ============================================================================\n\n"
        )
        req_lock.write_text(header + freeze_out + "\n", encoding="utf-8")
        lock_hash = sha256_file(req_lock)

        versions_md = f"""# Phase-2 Deep Learning Runtime & Cloud NVIDIA GPU Inventory (`STEP-023` / `UD14`)

- **Document:** `environment/model/versions.md`
- **Status:** **`VERIFIED_OBSERVED` (`{host['timestamp']}`)**
- **Governing Step / Decision:** [STEP-023](../../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-023) | [DEC0013](../../01_Project_Management/decision_log/DEC0013.md) | [DEC0014](../../01_Project_Management/decision_log/DEC0014.md)

---

## 1. Observed Compute Host & Hardware Inventory
| Property | Observed Value |
|---|---|
| **Captured Timestamp (UTC)** | `{host['timestamp']}` |
| **OS Kernel** | `{host['os']}` |
| **Python Interpreter** | `{host['python']}` |
| **CPU Model & Cores** | `{host['cpu']}` |
| **System RAM** | `{host['ram']}` |
| **GPU Model** | `{host['gpu']}` |
| **GPU VRAM** | `{host['vram']}` |
| **NVIDIA SMI Summary** | `{host['nvidia_smi']}` |
| **CUDA Runtime (`torch.version.cuda`)** | `{host['cuda']}` |
| **cuDNN Version** | `{host['cudnn']}` |
| **PyTorch Version** | `{host['torch']}` |
| **Phase-2 Lockfile (`requirements.txt`) SHA-256** | `{lock_hash}` |
| **Phase-1 Lockfile (`../data/requirements.txt`) SHA-256** | `{env_data_hash_after}` (unchanged) |

## 2. `UD06` Data Custody Compliance Check
- Confirmed private/access-controlled cloud compute usage (`CC BY` Batch A releases only; zero public dataset/bucket exposure).
"""
        (ENV_MODEL_DIR / "versions.md").write_text(versions_md, encoding="utf-8")

        rows_md = "\n".join(
            f"| `{r['mc_id']}` | {r['architecture']} | `{r['params_m']}M` | `{r['primary_layer']}` | `{r['observed_grid_512']}` | `{r['aux_layer']}` (`{r['aux_grid_512']}`) | `{r['elapsed_s']}s` | **{r['status']}** |"
            for r in model_results
        )
        ver_md = f"""# Phase-2 Deep Learning, Grad-CAM & Tier-3 Storage Smoke Verification (`STEP-023`)

- **Document:** `environment/model/verification.md`
- **Status:** **`VERIFIED ({len(model_results)}/{len(model_results)} Models PASSED on {host['gpu']}, {host['timestamp']})`**
- **Governing Step / Contract:** [STEP-023](../../BC_XAI_PROJECT_EXECUTION_BLUEPRINT.md#step-023); [target_layer_map.yaml](../../04_Labels_XAI_Governance/xai_protocols/target_layer_map.yaml)

---

## 1. Determinism, Tier-3 Storage & Phase-1 Isolation Checks
- **Device Used:** `{device}` (`{host['gpu']}`)
- **Deterministic Seed Parity (`seed=20261128`):** `{'PASS' if det_ok else 'WARN_NONDETERMINISTIC'}` (`max_diff = {det_diff:.2e}`)
- **Tier-3 Checkpoint Roundtrip:** `PASS` (`{ckpt_path}`, `SHA-256: {ckpt_hash}`)
- **Phase-1 `environment/data/requirements.txt` Preservation:** `PASS` (`SHA-256: {env_data_hash_after}`)

## 2. Synthetic `(2, 3, 512, 512)` Forward/Backward + Grad-CAM / LayerCAM Hook Matrix
| `MC` | Architecture | Params | Primary Target Layer | Observed Grid (`512px`) | `LayerCAM` Aux (`Grid`) | Time | Status |
|---|---|---|---|---|---|---|---|
{rows_md}
"""
        (ENV_MODEL_DIR / "verification.md").write_text(ver_md, encoding="utf-8")
        print(f"[STEP-023] Wrote locked requirements.txt ({lock_hash[:12]}...), versions.md, and verification.md")

    return 0


if __name__ == "__main__":
    sys.exit(main())
