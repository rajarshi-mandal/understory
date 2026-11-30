from __future__ import annotations

import re
from dataclasses import dataclass

import open_clip
import timm
import torch
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model
from torch import nn

BIOCLIP2 = "hf-hub:imageomics/bioclip-2"
CLIP_MEAN = (0.48145466, 0.4578275, 0.40821073)
CLIP_STD = (0.26862954, 0.26130258, 0.27577711)


class Normalize(nn.Module):
    def __init__(self, mean: tuple[float, ...], std: tuple[float, ...]):
        super().__init__()
        self.register_buffer("mean", torch.tensor(mean).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(std).view(1, 3, 1, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return (x - self.mean) / self.std


def load_bioclip(name: str = BIOCLIP2) -> tuple[nn.Module, object]:
    model, _, _ = open_clip.create_model_and_transforms(name)
    return model.eval(), open_clip.get_tokenizer(name)


class BioCLIPClassifier(nn.Module):
    image_size = 224

    def __init__(self, visual: nn.Module, head: nn.Linear):
        super().__init__()
        self.norm = Normalize(CLIP_MEAN, CLIP_STD)
        self.visual = visual
        self.head = head

    def embed(self, x: torch.Tensor) -> torch.Tensor:
        return F.normalize(self.visual(self.norm(x)), dim=-1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        e = self.embed(x)
        with torch.autocast(device_type=e.device.type, enabled=False):
            return self.head(e.to(self.head.weight.dtype).contiguous())


@dataclass
class LoraSpec:
    rank: int = 16
    alpha: int = 32
    dropout: float = 0.05
    last_blocks: int = 24
    n_blocks: int = 24


def apply_lora(visual: nn.Module, spec: LoraSpec) -> nn.Module:
    first = spec.n_blocks - spec.last_blocks
    blocks = "|".join(str(i) for i in range(first, spec.n_blocks))
    pattern = rf"transformer\.resblocks\.({blocks})\.(attn|mlp\.c_fc|mlp\.c_proj)"
    cfg = LoraConfig(r=spec.rank, lora_alpha=spec.alpha, lora_dropout=spec.dropout, target_modules=pattern)
    for p in visual.parameters():
        p.requires_grad_(False)
    model = get_peft_model(visual, cfg)
    n_adapted = sum(1 for n, _ in model.named_modules() if re.search(pattern + "$", n))
    if n_adapted != 3 * spec.last_blocks:
        raise RuntimeError(f"LoRA matched {n_adapted} modules, expected {3 * spec.last_blocks}")
    return model


STUDENT_ARCH = "mobilenetv4_conv_medium.e500_r256_in1k"
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def resolve_weights(spec: str) -> str:
    if spec.startswith("hf-hub:"):
        from huggingface_hub import hf_hub_download
        return hf_hub_download(spec.removeprefix("hf-hub:"), "open_clip_pytorch_model.bin")
    return spec


class StudentClassifier(nn.Module):
    def __init__(self, n_classes: int, arch: str = STUDENT_ARCH, pretrained: bool = True, image_size: int = 256,
                 drop_path_rate: float = 0.0, backbone_size: int = 0, weights_file: str = ""):
        super().__init__()
        self.arch, self.image_size = arch, image_size
        self.backbone_size = backbone_size or image_size
        kw = {"img_size": self.backbone_size} if arch.startswith("vit_") else {}
        if pretrained and weights_file:
            kw["pretrained_cfg_overlay"] = {"file": resolve_weights(weights_file)}
        self.backbone = timm.create_model(arch, pretrained=pretrained, num_classes=n_classes, drop_rate=0.2,
                                          drop_path_rate=drop_path_rate, **kw)
        head = self.backbone.get_classifier()
        nn.init.zeros_(head.weight)
        nn.init.zeros_(head.bias)
        cfg = self.backbone.pretrained_cfg
        self.norm = Normalize(tuple(cfg.get("mean", IMAGENET_MEAN)), tuple(cfg.get("std", IMAGENET_STD)))

    def prepare(self, x: torch.Tensor) -> torch.Tensor:
        x = self.norm(x)
        if self.backbone_size != self.image_size:
            x = F.interpolate(x, size=(self.backbone_size, self.backbone_size), mode="bilinear", align_corners=False)
        return x

    def features(self, x: torch.Tensor) -> torch.Tensor:
        b = self.backbone
        return b.forward_head(b.forward_features(self.prepare(x)), pre_logits=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.backbone(self.prepare(x))
