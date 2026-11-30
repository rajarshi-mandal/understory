from __future__ import annotations

import argparse
import json
import math
import time
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
import torch
from safetensors.torch import load_file, save_file
from torch import nn
from torch.utils.data import DataLoader

import predictions as P
from common import (GROUPS, MODELS, VISION, ClassRegistry, device, load_checkpoint, log, save_checkpoint,
                    seed_everything, setup_logging, start_run, write_json)
from datasets import ImageFrame, eval_transform, load_index, make_loader, to_unit, train_transform
from features import features_for
from losses import hierarchical_ce
from metrics import macro_f1, summary
from models import BioCLIPClassifier, LoraSpec, apply_lora, load_bioclip

EVAL_SPLITS = ("val", "cal", "test")
PROBE_DIR = MODELS / "teacher_probe"
LORA_DIR = MODELS / "teacher_lora"


def class_log_prior(labels: np.ndarray, n_classes: int) -> torch.Tensor:
    counts = np.bincount(labels, minlength=n_classes).astype(np.float64) + 1.0
    return torch.as_tensor(np.log(counts / counts.sum()), dtype=torch.float32)


def save_split_predictions(model: str, frames: dict[str, pd.DataFrame], logits: dict[str, np.ndarray],
                           registry: ClassRegistry) -> dict[str, dict]:
    report = {}
    for split, frame in frames.items():
        P.save(model, split, P.Predictions(frame["photo_id"].to_numpy(), frame["label"].to_numpy(), logits[split]))
    temperature = P.calibrate(model)
    for split, frame in frames.items():
        report[split] = summary(logits[split] / temperature, frame["label"].to_numpy(), len(registry))
    P.update_meta(model, metrics=report)
    log.info("%s (T=%.3f): %s", model, temperature,
             {s: {k: round(v, 4) for k, v in r.items()} for s, r in report.items()})
    return report


def fit_probe(x: np.ndarray, y: np.ndarray, n_classes: int, group_of_class: torch.Tensor, group_weight: float,
              weight_decay: float, log_prior: torch.Tensor, max_iter: int = 500) -> nn.Linear:
    xt = torch.as_tensor(x)
    mu, sd = xt.mean(0), xt.std(0) + 1e-6
    xs = (xt - mu) / sd
    yt = torch.as_tensor(y, dtype=torch.long)
    w = torch.zeros(n_classes, x.shape[1], requires_grad=True)
    b = torch.zeros(n_classes, requires_grad=True)
    opt = torch.optim.LBFGS([w, b], lr=1.0, max_iter=max_iter, history_size=20, line_search_fn="strong_wolfe",
                            tolerance_grad=1e-6, tolerance_change=1e-9)

    def closure() -> torch.Tensor:
        opt.zero_grad()
        loss, _ = hierarchical_ce(xs @ w.T + b, yt, group_of_class, len(GROUPS), log_prior, group_weight)
        loss = loss + 0.5 * weight_decay * (w * w).sum()
        loss.backward()
        return loss

    opt.step(closure)
    layer = nn.Linear(x.shape[1], n_classes)
    with torch.no_grad():
        layer.weight.copy_(w / sd)
        layer.bias.copy_(b - (w / sd) @ mu)
    return layer


def run_probe(registry: ClassRegistry, weight_decays: tuple[float, ...], group_weights: tuple[float, ...]) -> None:
    torch.set_num_threads(12)
    frames = {s: load_index([s]) for s in ("train", *EVAL_SPLITS)}
    feats = {s: features_for(f["photo_id"].to_numpy()) for s, f in frames.items()}
    tr = frames["train"]
    x_tr = np.concatenate([feats["train"]["center"], feats["train"]["flip"]])
    y_tr = np.concatenate([tr["label"].to_numpy()] * 2)
    log_prior = class_log_prior(tr["label"].to_numpy(), len(registry))
    group_of_class = torch.as_tensor(registry.group_ids)
    y_val = frames["val"]["label"].to_numpy()

    grid, best = [], {}
    for gw in group_weights:
        for wd in weight_decays:
            t0 = time.time()
            layer = fit_probe(x_tr, y_tr, len(registry), group_of_class, gw, wd, log_prior)
            with torch.no_grad():
                val_logits = layer(torch.as_tensor(feats["val"]["center"])).numpy()
            f1 = macro_f1(y_val, val_logits.argmax(1), len(registry))
            grid.append({"group_weight": gw, "weight_decay": wd, "val_macro_f1": f1})
            log.info("probe gw=%.2f wd=%.0e: val macro-F1 %.4f (%.0fs)", gw, wd, f1, time.time() - t0)
            if f1 > best.get(gw, (-1.0, None))[0]:
                best[gw] = (f1, layer, wd)
    write_json(VISION / "results" / "probe_grid.json", grid)

    for gw, (f1, layer, wd) in best.items():
        name = "probe"
        with torch.no_grad():
            logits = {s: layer(torch.as_tensor(feats[s]["center"])).numpy() for s in EVAL_SPLITS}
        save_split_predictions(name, {s: frames[s] for s in EVAL_SPLITS}, logits, registry)
        P.update_meta(name, group_weight=gw, weight_decay=wd)
        out = PROBE_DIR
        out.mkdir(parents=True, exist_ok=True)
        save_file({"weight": layer.weight.detach().contiguous(), "bias": layer.bias.detach().contiguous()},
                  out / "head.safetensors")
        write_json(out / "config.json", {"group_weight": gw, "weight_decay": wd, "val_macro_f1": f1,
                                         "classes": list(registry.keys)})


def load_probe_head(path=PROBE_DIR) -> nn.Linear:
    sd = load_file(path / "head.safetensors")
    layer = nn.Linear(sd["weight"].shape[1], sd["weight"].shape[0])
    layer.load_state_dict(sd)
    return layer


@dataclass
class LoraRunConfig:
    lora: LoraSpec
    epochs: int = 8
    batch_size: int = 64
    lr: float = 1e-4
    head_lr: float = 5e-5
    weight_decay: float = 0.01
    warmup_steps: int = 300
    group_weight: float = 0.5
    min_scale: float = 0.35
    patience: int = 2
    grad_clip: float = 1.0
    workers: int = 10
    seed: int = 0


def eval_loader(frame: pd.DataFrame, image_size: int, batch_size: int = 128, workers: int = 10,
                path_col: str = "cache_path") -> DataLoader:
    return make_loader(ImageFrame(frame, eval_transform(image_size), path_col), batch_size, shuffle=False,
                       workers=workers)


@torch.no_grad()
def predict_logits(model: nn.Module, loader: DataLoader, amp: bool = True) -> np.ndarray:
    model.eval()
    dev = next(model.parameters()).device
    out = []
    for x, _, _ in loader:
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=amp):
            out.append(model(to_unit(x, dev)).float().cpu().numpy())
    return np.concatenate(out)


def cosine_with_warmup(step: int, warmup: int, total: int) -> float:
    if step < warmup:
        return (step + 1) / warmup
    return 0.5 * (1.0 + math.cos(math.pi * min(1.0, (step - warmup) / max(1, total - warmup))))


def build_lora_teacher(spec: LoraSpec, head: nn.Linear) -> BioCLIPClassifier:
    clip, _ = load_bioclip()
    return BioCLIPClassifier(apply_lora(clip.visual, spec), head)


def lora_state(model: BioCLIPClassifier) -> dict[str, torch.Tensor]:
    return {k: v.detach().cpu().contiguous() for k, v in model.state_dict().items()
            if "lora_" in k or k.startswith("head.")}


def run_lora(registry: ClassRegistry, cfg: LoraRunConfig, resume: bool = False) -> None:
    start_run(LORA_DIR, cfg)
    seed_everything(cfg.seed)
    dev = device()
    frames = {s: load_index([s]) for s in ("train", *EVAL_SPLITS)}
    model = build_lora_teacher(cfg.lora, load_probe_head()).to(dev)
    log_prior = class_log_prior(frames["train"]["label"].to_numpy(), len(registry)).to(dev)
    group_of_class = torch.as_tensor(registry.group_ids, device=dev)

    lora_params = [p for n, p in model.named_parameters() if p.requires_grad and not n.startswith("head.")]
    opt = torch.optim.AdamW([
        {"params": lora_params, "lr": cfg.lr, "weight_decay": cfg.weight_decay},
        {"params": model.head.parameters(), "lr": cfg.head_lr, "weight_decay": 0.0},
    ])
    loader = make_loader(ImageFrame(frames["train"], train_transform(model.image_size, cfg.min_scale)),
                         cfg.batch_size, shuffle=True, workers=cfg.workers, drop_last=True, seed=cfg.seed)
    steps_per_epoch = len(loader)
    total = cfg.epochs * steps_per_epoch
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: cosine_with_warmup(s, cfg.warmup_steps, total))
    log.info("LoRA: %d trainable params, %d steps/epoch",
             sum(p.numel() for p in lora_params) + sum(p.numel() for p in model.head.parameters()), steps_per_epoch)

    y_val = frames["val"]["label"].to_numpy()
    val_loader = eval_loader(frames["val"], model.image_size, workers=cfg.workers)
    history, best_f1, bad_epochs, first_epoch = [], -1.0, 0, 0
    if resume and (LORA_DIR / "last.pt").exists():
        ck = load_checkpoint(LORA_DIR / "last.pt")
        model.load_state_dict(ck["model"], strict=False)
        opt.load_state_dict(ck["opt"])
        sched.load_state_dict(ck["sched"])
        history, best_f1, bad_epochs, first_epoch = ck["history"], ck["best_f1"], ck["bad_epochs"], ck["epoch"] + 1
        log.info("resumed after epoch %d (best val macro-F1 %.4f)", ck["epoch"], best_f1)
    for epoch in range(first_epoch, cfg.epochs):
        if bad_epochs >= cfg.patience:
            break
        loader.sampler.set_epoch(epoch)
        model.train()
        t0, run_loss = time.time(), 0.0
        for step, (x, y, _) in enumerate(loader):
            x, y = to_unit(x, dev), y.to(dev)
            with torch.autocast(dev.type, dtype=torch.bfloat16):
                logits = model(x)
            loss, parts = hierarchical_ce(logits, y, group_of_class, len(GROUPS), log_prior, cfg.group_weight)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(lora_params, cfg.grad_clip)
            opt.step()
            sched.step()
            run_loss += loss.item()
            if step % 100 == 0:
                log.info("epoch %d step %d/%d loss %.4f %s lr %.2e (%.1f img/s)", epoch, step, steps_per_epoch,
                         loss.item(), {k: round(v, 3) for k, v in parts.items()}, sched.get_last_lr()[0],
                         (step + 1) * cfg.batch_size / (time.time() - t0))
        val_logits = predict_logits(model, val_loader)
        f1 = macro_f1(y_val, val_logits.argmax(1), len(registry))
        history.append({"epoch": epoch, "train_loss": run_loss / steps_per_epoch, "val_macro_f1": f1,
                        "val_top1": float((val_logits.argmax(1) == y_val).mean()),
                        "minutes": (time.time() - t0) / 60})
        log.info("epoch %d: %s", epoch, history[-1])
        write_json(LORA_DIR / "history.json", history)
        if f1 > best_f1:
            best_f1, bad_epochs = f1, 0
            save_file(lora_state(model), LORA_DIR / "best.safetensors")
        else:
            bad_epochs += 1
        save_checkpoint(LORA_DIR / "last.pt", model=lora_state(model), opt=opt.state_dict(),
                        sched=sched.state_dict(), epoch=epoch, history=history, best_f1=best_f1,
                        bad_epochs=bad_epochs)
        if bad_epochs >= cfg.patience:
            log.info("early stop after epoch %d (best val macro-F1 %.4f)", epoch, best_f1)

    model = load_lora_teacher(dev)
    logits = {s: predict_logits(model, eval_loader(frames[s], model.image_size, workers=cfg.workers))
              for s in EVAL_SPLITS}
    save_split_predictions("lora", {s: frames[s] for s in EVAL_SPLITS}, logits, registry)


def load_lora_teacher(dev: torch.device) -> BioCLIPClassifier:
    cfg = json.loads((LORA_DIR / "config.json").read_text())["config"]
    state = load_file(LORA_DIR / "best.safetensors")
    head = nn.Linear(state["head.weight"].shape[1], state["head.weight"].shape[0])
    model = build_lora_teacher(LoraSpec(**cfg["lora"]), head)
    missing, unexpected = model.load_state_dict(state, strict=False)
    if unexpected or any("lora_" in k or k.startswith("head.") for k in missing):
        raise RuntimeError(f"bad LoRA checkpoint: unexpected={unexpected[:3]}")
    model.visual = model.visual.merge_and_unload()
    return model.to(dev).eval()


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("probe")
    pr.add_argument("--weight-decays", type=float, nargs="+", default=[1e-4, 1e-3, 1e-2, 3e-2, 1e-1])
    pr.add_argument("--group-weights", type=float, nargs="+", default=[0.5])
    lo = sub.add_parser("lora")
    for f, default in asdict(LoraRunConfig(LoraSpec())).items():
        if f != "lora":
            lo.add_argument(f"--{f.replace('_', '-')}", type=type(default),
                            default=default)
    for f, default in asdict(LoraSpec()).items():
        lo.add_argument(f"--lora-{f.replace('_', '-')}", type=type(default), default=default)
    lo.add_argument("--resume", action="store_true", help="continue from teacher_lora/last.pt")
    args = ap.parse_args()

    setup_logging()
    registry = ClassRegistry.load()
    if args.cmd == "probe":
        run_probe(registry, tuple(args.weight_decays), tuple(args.group_weights))
    else:
        spec = LoraSpec(**{f: getattr(args, f"lora_{f}") for f in asdict(LoraSpec())})
        run_cfg = LoraRunConfig(lora=spec, **{f: getattr(args, f) for f in asdict(LoraRunConfig(spec)) if f != "lora"})
        run_lora(registry, run_cfg, resume=args.resume)


if __name__ == "__main__":
    main()
