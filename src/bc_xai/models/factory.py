"""STEP-025: Unified MC0001-MC0009 PyTorch / timm factory and Grad-CAM layer resolver."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Callable


@dataclass(frozen=True)
class ArchitectureSpec:
    """Immutable metadata binding MC#### to constructor, head attribute, and Grad-CAM target."""

    candidate_id: str
    name: str
    library: str
    constructor: str
    weights_tag: str
    default_gradcam_layer: str
    layercam_highres_layer: str
    reshape_transform_name: str | None = None


ARCHITECTURE_SPECS: dict[str, ArchitectureSpec] = {
    "MC0001": ArchitectureSpec("MC0001", "VGG16", "torchvision", "vgg16", "VGG16_Weights.IMAGENET1K_V1", "features[-2]", "features[21]"),
    "MC0002": ArchitectureSpec("MC0002", "ResNet50", "torchvision", "resnet50", "ResNet50_Weights.IMAGENET1K_V2", "layer4[-1]", "layer3[-1]"),
    "MC0003": ArchitectureSpec("MC0003", "DenseNet121", "torchvision", "densenet121", "DenseNet121_Weights.IMAGENET1K_V1", "features.norm5", "features.denseblock3"),
    "MC0004": ArchitectureSpec("MC0004", "EfficientNetB0", "torchvision", "efficientnet_b0", "EfficientNet_B0_Weights.IMAGENET1K_V1", "features[-1]", "features[-3]"),
    "MC0005": ArchitectureSpec("MC0005", "InceptionV3", "torchvision", "inception_v3", "Inception_V3_Weights.IMAGENET1K_V1", "Mixed_7c", "Mixed_6e"),
    "MC0006": ArchitectureSpec("MC0006", "MobileNetV2", "torchvision", "mobilenet_v2", "MobileNet_V2_Weights.IMAGENET1K_V2", "features[-1]", "features[13]"),
    "MC0007": ArchitectureSpec("MC0007", "Xception", "timm", "legacy_xception", "legacy_xception.tf_in1k", "act4", "block12"),
    "MC0008": ArchitectureSpec("MC0008", "ConvNeXt-Tiny", "torchvision", "convnext_tiny", "ConvNeXt_Tiny_Weights.IMAGENET1K_V1", "features[-1]", "features[-3]"),
    "MC0009": ArchitectureSpec("MC0009", "Swin-Tiny", "torchvision", "swin_t", "Swin_T_Weights.IMAGENET1K_V1", "features[-1][-1].norm1", "features[-3][-1].norm1", "bhwc_to_bchw"),
}

_INDEX_TOKEN_RE = re.compile(r"^([A-Za-z0-9_]+)?((?:\[-?\d+\])+)$")


def swin_bhwc_to_bchw(tensor: Any) -> Any:
    """Convert torchvision Swin output tensor [B, H, W, C] dynamically to [B, C, H, W]."""
    return tensor.permute(0, 3, 1, 2)


def resolve_module_by_path(root_module: Any, dotted_path: str) -> Any:
    """Resolve dotted + bracketed module path (e.g. 'features[-1][-1].norm1') dynamically."""
    cur = root_module
    for part in dotted_path.split("."):
        m = _INDEX_TOKEN_RE.match(part)
        if m:
            attr, idx_str = m.group(1), m.group(2)
            if attr:
                cur = getattr(cur, attr)
            for idx_tok in re.findall(r"\[(-?\d+)\]", idx_str):
                cur = cur[int(idx_tok)]
        else:
            cur = getattr(cur, part)
    return cur


def _replace_head_with_binary_linear(backbone: Any, candidate_id: str) -> tuple[Any, list[Any]]:
    import torch.nn as nn

    if candidate_id == "MC0001":  # VGG16
        in_f = backbone.classifier[6].in_features
        backbone.classifier[6] = nn.Linear(in_f, 1)
        return backbone, [backbone.classifier]
    if candidate_id in {"MC0002", "MC0005"}:  # ResNet50, InceptionV3
        in_f = backbone.fc.in_features
        backbone.fc = nn.Linear(in_f, 1)
        return backbone, [backbone.fc]
    if candidate_id == "MC0003":  # DenseNet121
        in_f = backbone.classifier.in_features
        backbone.classifier = nn.Linear(in_f, 1)
        return backbone, [backbone.classifier]
    if candidate_id in {"MC0004", "MC0006"}:  # EfficientNetB0, MobileNetV2
        in_f = backbone.classifier[1].in_features
        backbone.classifier[1] = nn.Linear(in_f, 1)
        return backbone, [backbone.classifier]
    if candidate_id == "MC0007":  # Xception (timm legacy_xception)
        in_f = backbone.fc.in_features if hasattr(backbone, "fc") else backbone.get_classifier().in_features
        if hasattr(backbone, "reset_classifier"):
            backbone.reset_classifier(1)
            return backbone, [backbone.get_classifier()]
        backbone.fc = nn.Linear(in_f, 1)
        return backbone, [backbone.fc]
    if candidate_id == "MC0008":  # ConvNeXt-Tiny
        in_f = backbone.classifier[2].in_features
        backbone.classifier[2] = nn.Linear(in_f, 1)
        return backbone, [backbone.classifier]
    if candidate_id == "MC0009":  # Swin-Tiny
        in_f = backbone.head.in_features
        backbone.head = nn.Linear(in_f, 1)
        return backbone, [backbone.head]
    raise KeyError(f"Unsupported candidate_id: {candidate_id}")


def build_model_bundle(
    candidate_id: str,
    pretrained: bool = True,
    target_layer_override: str | None = None,
) -> tuple[Any, ArchitectureSpec, Any, Callable[[Any], Any] | None]:
    """Construct unified binary [B, 1] raw-logit model + bound Grad-CAM target layer & reshape hook."""
    import torch.nn as nn
    import torchvision.models as tvm

    if candidate_id not in ARCHITECTURE_SPECS:
        raise KeyError(f"Unknown candidate_id {candidate_id!r}; expected one of {sorted(ARCHITECTURE_SPECS)}")
    spec = ARCHITECTURE_SPECS[candidate_id]

    if spec.library == "torchvision":
        ctor = getattr(tvm, spec.constructor)
        kwargs: dict[str, Any] = {}
        if pretrained:
            weights_cls_name, enum_member = spec.weights_tag.split(".", 1)
            weights_enum = getattr(tvm, weights_cls_name)
            kwargs["weights"] = getattr(weights_enum, enum_member)
        else:
            kwargs["weights"] = None
            if candidate_id == "MC0005":
                kwargs["aux_logits"] = False
                kwargs["init_weights"] = False
        backbone = ctor(**kwargs)
        if candidate_id == "MC0005" and hasattr(backbone, "aux_logits"):
            backbone.aux_logits = False
            backbone.AuxLogits = None
    elif spec.library == "timm":
        import timm

        backbone = timm.create_model(spec.constructor, pretrained=pretrained, num_classes=1)
    else:
        raise ValueError(f"Unsupported library {spec.library!r}")

    backbone, head_modules = _replace_head_with_binary_linear(backbone, candidate_id)

    # Disable inplace=True ReLU to prevent backward hook autograd view errors across DenseNet/VGG.
    for mod in backbone.modules():
        if isinstance(mod, nn.ReLU):
            mod.inplace = False

    head_param_ids = {id(p) for hm in head_modules for p in hm.parameters()}

    class _UnifiedBinaryModel(nn.Module):
        def __init__(self, net: nn.Module, spec_meta: ArchitectureSpec) -> None:
            super().__init__()
            self.backbone = net
            self.spec = spec_meta

        def set_backbone_trainable(self, trainable: bool) -> None:
            for p in self.backbone.parameters():
                p.requires_grad = True if id(p) in head_param_ids else trainable

        def parameter_groups(self) -> tuple[list[Any], list[Any]]:
            head_p = [p for p in self.backbone.parameters() if id(p) in head_param_ids]
            trunk_p = [p for p in self.backbone.parameters() if id(p) not in head_param_ids]
            return head_p, trunk_p

        def forward(self, x: Any) -> Any:
            out = self.backbone(x)
            if hasattr(out, "logits"):
                out = out.logits
            elif isinstance(out, tuple):
                out = out[0]
            return out

    wrapped = _UnifiedBinaryModel(backbone, spec)
    layer_str = target_layer_override or spec.default_gradcam_layer
    target_layer = resolve_module_by_path(wrapped.backbone, layer_str)
    reshape_fn = swin_bhwc_to_bchw if spec.reshape_transform_name == "bhwc_to_bchw" else None
    return wrapped, spec, target_layer, reshape_fn


def count_model_parameters(model: Any) -> tuple[int, int]:
    """Return (total_params, trainable_params) counts."""
    total = sum(p.numel() for p in model.parameters())
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    return int(total), int(trainable)
