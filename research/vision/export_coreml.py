from __future__ import annotations

import argparse
import time

import coremltools as ct
import numpy as np
import pandas as pd
import torch
from coremltools.optimize.coreml import (OpLinearQuantizerConfig, OpPalettizerConfig, OptimizationConfig,
                                         linear_quantize_weights, palettize_weights)
from timm.utils.model import reparameterize_model
from PIL import Image
from torch import nn

import predictions as P
from common import MODELS, REPO, ClassRegistry, log, setup_logging
from datasets import eval_transform, load_index
from metrics import summary
from student import load_student

PACKAGE = MODELS / "Understory.mlpackage"
SIDECAR = MODELS / "Understory.conformal.json"


class CoreMLWrapper(nn.Module):
    def __init__(self, student: nn.Module, temperature: float):
        super().__init__()
        self.student = student
        self.inv_t = 1.0 / temperature

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.student(x) * self.inv_t, dim=-1)


def compress(mlmodel: ct.models.MLModel, weights: str) -> ct.models.MLModel:
    if weights == "int8":
        return linear_quantize_weights(mlmodel, OptimizationConfig(
            global_config=OpLinearQuantizerConfig(mode="linear_symmetric", dtype="int8", granularity="per_channel")))
    if weights.startswith("mlp"):
        mlp = [op.weight.op.name for op in mlmodel._mil_program.functions["main"].operations
               if op.op_type == "linear" and op.weight.op is not None and "mlp" in op.weight.op.name
               and ("fc1" in op.weight.op.name or "fc2" in op.weight.op.name)]
        if not mlp:
            raise ValueError("no transformer MLP weights found")
        mlmodel = palettize_weights(mlmodel, OptimizationConfig(global_config=None, op_name_configs={
            k: OpPalettizerConfig(mode="kmeans", nbits=int(weights[3:]), granularity="per_grouped_channel",
                                  group_size=16) for k in mlp}))
        return compress(mlmodel, "int8")
    raise ValueError(weights)


def convert(registry: ClassRegistry, student_name: str, weights: str = "mlp4") -> ct.models.MLModel:
    student = reparameterize_model(load_student(torch.device("cpu"), student_name))
    temperature = P.meta(student_name)["temperature"]
    size = student.image_size
    n_classes = len(registry)

    def fp16(op) -> bool:
        return not (op.op_type == "softmax" and tuple(op.outputs[0].shape)[-1:] == (n_classes,))

    traced = torch.jit.trace(CoreMLWrapper(student, temperature).eval(), torch.rand(1, 3, size, size))
    mlmodel = ct.convert(
        traced,
        inputs=[ct.ImageType(name="image", shape=(1, 3, size, size), scale=1 / 255.0, bias=[0.0, 0.0, 0.0],
                             color_layout=ct.colorlayout.RGB)],
        classifier_config=ct.ClassifierConfig(list(registry.keys)),
        compute_precision=ct.transform.FP16ComputePrecision(op_selector=fp16),
        minimum_deployment_target=(ct.target.iOS18 if weights.startswith("mlp") else ct.target.iOS17),
        convert_to="mlprogram",
    )
    mlmodel = compress(mlmodel, weights)
    mlmodel.author = "Understory (Rajarshi Mandal, Lexington MA)"
    mlmodel.short_description = ("Invasive plant / spotted lanternfly classifier (43 classes) distilled from "
                                 "BioCLIP 2; read Understory.conformal.json for PULL / INSPECT / DON'T PULL.")
    mlmodel.license = ("Trained on CC0 / CC-BY / CC-BY-NC iNaturalist photos (see data/raw/inat/attributions.csv); "
                       "non-commercial use.")
    mlmodel.version = "1.0"
    mlmodel.user_defined_metadata["temperature_folded"] = f"{temperature:.4f}"
    return mlmodel


def coreml_probs(mlmodel: ct.models.MLModel, frame: pd.DataFrame, keys: list[str], size: int,
                 batch: int = 64) -> np.ndarray:
    tf = eval_transform(size)
    out = np.zeros((len(frame), len(keys)), np.float64)
    paths = [REPO / p for p in frame["cache_path"]]
    t0 = time.time()
    for s in range(0, len(paths), batch):
        imgs = []
        for path in paths[s:s + batch]:
            with Image.open(path) as im:
                arr = tf(im.convert("RGB")).permute(1, 2, 0).numpy()
            imgs.append({"image": Image.fromarray(arr)})
        for i, res in enumerate(mlmodel.predict(imgs)):
            probs = res["classLabel_probs"]
            out[s + i] = [probs[k] for k in keys]
        if s % (batch * 100) == 0:
            log.info("core ml: %d/%d (%.0f img/s)", s + len(imgs), len(paths), (s + len(imgs)) / (time.time() - t0))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--student", default="student_bioclip", help="student run name under data/models/vision")
    ap.add_argument("--weights", default="mlp4", help="mlpN (N-bit palettised MLP weights, the rest int8) | int8")
    args = ap.parse_args()
    setup_logging()
    registry = ClassRegistry.load()
    keys = list(registry.keys)
    name = f"{args.student}_coreml" + ("" if args.weights == "int8" else f"_{args.weights}")
    package = PACKAGE
    mlmodel = convert(registry, args.student, args.weights)
    mlmodel.user_defined_metadata["weights"] = args.weights
    mlmodel.user_defined_metadata["sidecar"] = SIDECAR.name
    mlmodel.save(str(package))
    size_mb = sum(f.stat().st_size for f in package.rglob("*") if f.is_file()) / 1e6
    log.info("saved %s (%.1f MB)", package, size_mb)

    mlmodel = ct.models.MLModel(str(package), compute_units=ct.ComputeUnit.CPU_AND_NE)
    image_size = load_student(torch.device("cpu"), args.student).image_size
    for split in ("val", "cal", "test"):
        frame = load_index([split])
        probs = coreml_probs(mlmodel, frame, keys, image_size)
        P.save(name, split, P.Predictions(frame["photo_id"].to_numpy(), frame["label"].to_numpy(),
                                          np.log(np.clip(probs, 1e-300, None))))
    P.update_meta(name, temperature=1.0, size_mb=size_mb)

    ref, ref_probs = P.calibrated_probs(args.student, "test")
    cm_preds, cm_probs = P.calibrated_probs(name, "test")
    if not np.array_equal(ref.photo_id, cm_preds.photo_id):
        raise RuntimeError("PyTorch and Core ML predictions are not aligned")
    agreement = {"top1_agreement": float((ref_probs.argmax(1) == cm_probs.argmax(1)).mean()),
                 "mean_abs_prob_diff": float(np.abs(ref_probs - cm_probs).mean()),
                 "max_abs_prob_diff": float(np.abs(ref_probs - cm_probs).max()), "size_mb": size_mb}
    log.info("Core ML vs PyTorch on the MA holdout: %s", agreement)
    metrics = summary(cm_probs, cm_preds.label, len(registry), is_probs=True)
    P.update_meta(name, metrics={"test": metrics}, agreement=agreement)


if __name__ == "__main__":
    main()
