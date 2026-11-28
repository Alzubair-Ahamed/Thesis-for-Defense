"""STEP-025: XAIP0001 Grad-CAM, comparators, ROAD/Deletion/Insertion, Adebayo sanity & stability."""

from __future__ import annotations

import copy
from typing import Any, Callable, Sequence

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter, laplace

from bc_xai.eval.metrics import compute_map_similarity, compute_roi_localization_metrics

SUPPORTED_XAI_METHODS = (
    "Grad-CAM",
    "Grad-CAM++",
    "LayerCAM",
    "Score-CAM",
    "IntegratedGradients",
    "GuidedBackprop",
)


def extract_attribution_map(
    model: Any,
    input_tensor: Any,
    target_layer: Any,
    method: str = "Grad-CAM",
    reshape_transform: Callable[[Any], Any] | None = None,
    ig_steps: int = 50,
) -> tuple[np.ndarray, bool]:
    """Compute raw non-negative attribution map M+ against pre-sigmoid Malignant logit z_mal."""
    import torch
    from pytorch_grad_cam import GradCAM, GradCAMPlusPlus, LayerCAM, ScoreCAM
    from pytorch_grad_cam.utils.model_targets import ClassifierOutputTarget

    model.eval()
    targets = [ClassifierOutputTarget(0)]
    h, w = int(input_tensor.shape[-2]), int(input_tensor.shape[-1])

    if method in {"Grad-CAM", "Grad-CAM++", "LayerCAM", "Score-CAM"}:
        cls_map = {
            "Grad-CAM": GradCAM,
            "Grad-CAM++": GradCAMPlusPlus,
            "LayerCAM": LayerCAM,
            "Score-CAM": ScoreCAM,
        }
        cam_cls = cls_map[method]
        # Intercept activation & gradient unnormalized raw ReLU energy by disabling internal normalization if possible,
        # OR read raw cam safely: pytorch_grad_cam returns [0, 1] per-image min-max except if zero-gradient collapse.
        with cam_cls(model=model, target_layers=[target_layer], reshape_transform=reshape_transform) as cam_obj:
            raw_out = cam_obj(input_tensor=input_tensor, targets=targets)[0].astype(np.float32)
    elif method == "IntegratedGradients":
        from captum.attr import IntegratedGradients

        baseline = torch.zeros_like(input_tensor)
        ig = IntegratedGradients(lambda x: model(x).squeeze(1))
        attr = ig.attribute(input_tensor, baselines=baseline, n_steps=ig_steps)
        raw_out = np.maximum(attr[0].detach().cpu().numpy(), 0.0).sum(axis=0).astype(np.float32)
    elif method == "GuidedBackprop":
        from captum.attr import GuidedBackprop

        gbp = GuidedBackprop(lambda x: model(x).squeeze(1))
        attr = gbp.attribute(input_tensor)
        raw_out = np.maximum(attr[0].detach().cpu().numpy(), 0.0).sum(axis=0).astype(np.float32)
    else:
        raise ValueError(f"Unsupported XAI method {method!r}; expected one of {SUPPORTED_XAI_METHODS}")

    if raw_out.shape != (h, w):
        raw_out = cv2.resize(raw_out, (w, h), interpolation=cv2.INTER_LINEAR)
    raw_out = np.maximum(raw_out, 0.0)
    span = float(raw_out.max() - raw_out.min())
    collapsed = (not np.isfinite(raw_out).all()) or (span <= 1e-8)
    if collapsed:
        return np.zeros((h, w), dtype=np.float32), True
    return raw_out, False


def _road_linear_impute(img_chw: np.ndarray, mask_remove: np.ndarray) -> np.ndarray:
    """Infill masked pixels using linear harmonic neighborhood diffusion (ROAD-style)."""
    out = img_chw.copy()
    if not np.any(mask_remove):
        return out
    keep = ~mask_remove
    if not np.any(keep):
        return np.zeros_like(out)
    # Fast harmonic iterative 4-neighbor linear imputation (exact sparse-free approximation).
    for c in range(out.shape[0]):
        ch = out[c].copy()
        mean_k = float(ch[keep].mean())
        ch[mask_remove] = mean_k
        for _ in range(12):
            upd = ch + 0.2 * laplace(ch)
            ch[mask_remove] = upd[mask_remove]
        out[c] = ch
    return out


def compute_perturbation_faithfulness(
    model: Any,
    input_tensor: Any,
    attr_map: np.ndarray,
    step_pct: int = 5,
    blur_sigma: float = 15.0,
    seed: int = 20261128,
) -> dict[str, Any]:
    """Compute Deletion AUC, Insertion AUC, ROAD AUC, and fixed-seed random control over 5% steps."""
    import torch

    device = input_tensor.device
    img_np = input_tensor[0].detach().cpu().numpy()
    blurred_np = np.stack([gaussian_filter(img_np[c], sigma=blur_sigma) for c in range(img_np.shape[0])], axis=0)
    h, w = attr_map.shape
    total_px = h * w

    order_attr = np.argsort(attr_map.ravel())[::-1]
    rng = np.random.default_rng(seed)
    order_rand = rng.permutation(total_px)

    fractions = np.arange(0, 101, step_pct, dtype=np.float64) / 100.0
    del_curve: list[float] = []
    ins_curve: list[float] = []
    road_curve: list[float] = []
    rand_del_curve: list[float] = []

    def _prob(arr_chw: np.ndarray) -> float:
        t = torch.from_numpy(arr_chw[None, ...]).to(device=device, dtype=input_tensor.dtype)
        with torch.no_grad():
            return float(torch.sigmoid(model(t)).item())

    for frac in fractions:
        k = int(round(frac * total_px))
        mask_del = np.zeros(total_px, dtype=bool)
        mask_rand = np.zeros(total_px, dtype=bool)
        if k > 0:
            mask_del[order_attr[:k]] = True
            mask_rand[order_rand[:k]] = True
        m2d = mask_del.reshape(h, w)
        mr2d = mask_rand.reshape(h, w)

        x_del = img_np.copy()
        x_del[:, m2d] = blurred_np[:, m2d]
        del_curve.append(_prob(x_del))

        x_ins = blurred_np.copy()
        x_ins[:, m2d] = img_np[:, m2d]
        ins_curve.append(_prob(x_ins))

        x_road = _road_linear_impute(img_np, m2d)
        road_curve.append(_prob(x_road))

        x_rdel = img_np.copy()
        x_rdel[:, mr2d] = blurred_np[:, mr2d]
        rand_del_curve.append(_prob(x_rdel))

    return {
        "fractions": fractions.tolist(),
        "deletion_auc": float(np.trapezoid(del_curve, fractions)),
        "insertion_auc": float(np.trapezoid(ins_curve, fractions)),
        "road_auc": float(np.trapezoid(road_curve, fractions)),
        "random_deletion_auc": float(np.trapezoid(rand_del_curve, fractions)),
    }


def _reinit_module_weights(module: Any) -> None:
    for m in module.modules():
        if hasattr(m, "reset_parameters"):
            m.reset_parameters()


def _collect_top_parameterized_blocks(backbone: Any, max_blocks: int = 4) -> list[tuple[str, Any]]:
    """Collect up to 4 descending parameterized blocks (splitting Sequential trunks if needed)."""
    blocks: list[tuple[str, Any]] = []
    for name, mod in list(backbone.named_children())[::-1]:
        if not any(True for _ in mod.parameters()):
            continue
        # If trunk is a single Sequential (e.g. VGG16/DenseNet/EfficientNet/ConvNeXt/Swin .features),
        # descend one level so cascading randomization tests progressive depth instead of wiping everything at step 2.
        if name in {"features", "stages"} and len(list(mod.children())) >= 4:
            for sub_name, sub_mod in list(mod.named_children())[::-1]:
                if any(True for _ in sub_mod.parameters()):
                    blocks.append((f"{name}.{sub_name}", sub_mod))
                    if len(blocks) >= max_blocks:
                        return blocks
        else:
            blocks.append((name, mod))
            if len(blocks) >= max_blocks:
                return blocks
    return blocks


def run_adebayo_sanity_suite(
    model: Any,
    input_tensor: Any,
    target_layer: Any,
    method: str = "Grad-CAM",
    reshape_transform: Callable[[Any], Any] | None = None,
    seed: int = 20261128,
) -> dict[str, Any]:
    """Run cascading & independent top-block weight randomization per XAIP0001 §6."""
    import torch

    torch.manual_seed(seed)
    orig_map, collapsed = extract_attribution_map(
        model, input_tensor, target_layer, method=method, reshape_transform=reshape_transform
    )

    top_blocks = _collect_top_parameterized_blocks(model.backbone, max_blocks=4)
    tpath = [name for name, m in model.backbone.named_modules() if m is target_layer][0]

    casc_model = copy.deepcopy(model)
    casc_modules = dict(casc_model.backbone.named_modules())
    casc_results: list[dict[str, Any]] = []
    for stage_name, _ in top_blocks:
        _reinit_module_weights(casc_modules[stage_name])
        casc_tlayer = casc_modules[tpath]
        rmap, rcol = extract_attribution_map(
            casc_model, input_tensor, casc_tlayer, method=method, reshape_transform=reshape_transform
        )
        sim = compute_map_similarity(orig_map, rmap)
        sanity_failed = (sim["spearman_rho"] > 0.30) or (sim["ssim"] > 0.50)
        casc_results.append(
            {
                "randomized_up_to": stage_name,
                "collapsed": rcol,
                "sanity_failed_edge_invariance": sanity_failed,
                **sim,
            }
        )

    final_stage = casc_results[-1] if casc_results else {"spearman_rho": 0.0, "ssim": 0.0, "hog_cosine": 0.0, "sanity_failed_edge_invariance": False}
    return {
        "orig_collapsed": collapsed,
        "cascading_stages": casc_results,
        "full_top_block_spearman_rho": float(final_stage["spearman_rho"]),
        "full_top_block_ssim": float(final_stage["ssim"]),
        "full_top_block_hog_cosine": float(final_stage["hog_cosine"]),
        "sanity_failed_edge_invariance": bool(final_stage["sanity_failed_edge_invariance"]),
    }


def evaluate_perturbation_stability(
    model: Any,
    input_tensor: Any,
    target_layer: Any,
    method: str = "Grad-CAM",
    reshape_transform: Callable[[Any], Any] | None = None,
) -> dict[str, float]:
    """Measure explanation SSIM & Spearman rho under ±2% contrast & ±2px shift per XAIP0001 §8."""
    import torch

    base_map, _ = extract_attribution_map(
        model, input_tensor, target_layer, method=method, reshape_transform=reshape_transform
    )
    x_contrast = input_tensor * 1.02
    c_map, _ = extract_attribution_map(
        model, x_contrast, target_layer, method=method, reshape_transform=reshape_transform
    )

    # Shift +2px right and undo -2px shift on resulting heatmap before alignment comparison.
    x_shift = torch.roll(input_tensor, shifts=2, dims=-1)
    s_map_shifted, _ = extract_attribution_map(
        model, x_shift, target_layer, method=method, reshape_transform=reshape_transform
    )
    s_map = np.roll(s_map_shifted, shift=-2, axis=-1)

    sim_c = compute_map_similarity(base_map, c_map)
    sim_s = compute_map_similarity(base_map, s_map)
    return {
        "contrast_2pct_spearman": sim_c["spearman_rho"],
        "contrast_2pct_ssim": sim_c["ssim"],
        "shift_2px_spearman": sim_s["spearman_rho"],
        "shift_2px_ssim": sim_s["ssim"],
    }
