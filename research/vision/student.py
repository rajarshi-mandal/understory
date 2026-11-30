from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from safetensors.torch import load_file, save_file
from timm.optim import param_groups_layer_decay

from common import (FALL_DOY, FALL_PAIR, GROUPS, HARD_CLASSES, MODELS, PROCESSED, ClassRegistry, device,
                    load_checkpoint, log, save_checkpoint, seed_everything, setup_logging, start_run, write_json)
from datasets import ViewBank, ViewEpochSampler, load_index, make_loader, to_unit
from losses import distillation_kl_terms, hierarchical_ce_terms, weighted_mean
from metrics import macro_f1
from models import BioCLIPClassifier, StudentClassifier
from teacher import (EVAL_SPLITS, class_log_prior, cosine_with_warmup, eval_loader, fit_probe, load_lora_teacher,
                     predict_logits, save_split_predictions)

BANKS = PROCESSED / "teacher_bank"


@dataclass
class StudentConfig:
    name: str = "student_bioclip"
    teacher: str = "lora"
    arch: str = "vit_base_patch16_clip_224.laion2b"
    image_size: int = 256
    backbone_size: int = 224
    weights_file: str = "hf-hub:imageomics/bioclip"
    n_views: int = 16
    epochs: int = 15
    batch_size: int = 128
    lr: float = 7e-5
    head_lr_mult: float = 1.0
    weight_decay: float = 0.05
    warmup_epochs: float = 1.0
    kd_weight: float = 0.7
    kd_temperature: float = 2.0
    group_weight: float = 0.5
    min_scale: float = 0.35
    drop_path_rate: float = 0.1
    hard_pair_weight: float = 2.0
    hard_fall_weight: float = 3.0
    kd_mask_teacher_errors: bool = True
    fall_recolor_classes: str = "highbush_blueberry,virginia_creeper,poison_ivy"
    fall_recolor_p: float = 0.5
    lowres_p: float = 0.15
    mosaic_p: float = 0.15
    layer_decay: float = 0.7
    lp_init: bool = True
    lp_weight_decay: float = 1e-2
    amp: bool = True
    grad_clip: float = 1.0
    patience: int = 4
    workers: int = 12
    seed: int = 0


def in_fall_window(frame: pd.DataFrame) -> np.ndarray:
    doy = frame["doy"].to_numpy(float, na_value=np.nan)
    return frame["colored_leaves"].fillna(False).to_numpy(bool) | ((doy >= FALL_DOY[0]) & (doy <= FALL_DOY[1]))


def load_teacher(kind: str, dev: torch.device) -> BioCLIPClassifier:
    if kind == "lora":
        return load_lora_teacher(dev)
    raise ValueError(kind)


def load_student(dev: torch.device, name: str = "student") -> StudentClassifier:
    run_dir = MODELS / name
    cfg = json.loads((run_dir / "config.json").read_text())["config"]
    n_classes = len(ClassRegistry.load())
    model = StudentClassifier(n_classes, cfg["arch"], pretrained=False, image_size=cfg["image_size"],
                              backbone_size=cfg.get("backbone_size", 0))
    model.load_state_dict(load_file(run_dir / "best.safetensors"))
    return model.to(dev).eval()


@torch.no_grad()
def teacher_bank(cfg: StudentConfig, frame: pd.DataFrame, n_classes: int, dev: torch.device) -> np.ndarray:
    path = BANKS / f"{cfg.teacher}_v{cfg.n_views}_s{cfg.seed}_m{cfg.min_scale}_{cfg.image_size}px.npz"
    photo_ids = frame["photo_id"].to_numpy()
    if path.exists():
        with np.load(path) as z:
            if np.array_equal(z["photo_id"], photo_ids):
                log.info("teacher bank: cached %s", path)
                return z["logits"]
    teacher = load_teacher(cfg.teacher, dev)
    ds = ViewBank(frame, cfg.image_size, cfg.n_views, cfg.min_scale, cfg.seed)
    out = np.zeros((len(ds), n_classes), np.float16)
    t0 = time.time()
    for b, (x, _, k) in enumerate(make_loader(ds, cfg.batch_size, shuffle=False, workers=cfg.workers)):
        x = to_unit(x, dev)
        with torch.autocast(dev.type, dtype=torch.bfloat16):
            logits = teacher(F.interpolate(x, size=teacher.image_size, mode="bilinear", align_corners=False))
        out[k[:, 0].numpy()] = logits.float().cpu().numpy()
        if b % 200 == 0:
            log.info("teacher bank: %d/%d views (%.0f img/s)", (b + 1) * cfg.batch_size, len(ds),
                     (b + 1) * cfg.batch_size / (time.time() - t0))
    bank = out.reshape(len(frame), cfg.n_views, n_classes)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, photo_id=photo_ids, logits=bank)
    del teacher
    if dev.type == "mps":
        torch.mps.empty_cache()
    return bank


def param_groups(student: StudentClassifier, cfg: StudentConfig) -> list[dict]:
    head_ids = {id(p) for p in student.backbone.get_classifier().parameters()}
    no_decay = student.backbone.no_weight_decay() if hasattr(student.backbone, "no_weight_decay") else ()
    base = param_groups_layer_decay(student.backbone, weight_decay=cfg.weight_decay, no_weight_decay_list=no_decay,
                                    layer_decay=cfg.layer_decay)
    groups = []
    for g in base:
        for is_head in (False, True):
            params = [p for p in g["params"] if (id(p) in head_ids) == is_head]
            if params:
                scale = g["lr_scale"] * (cfg.head_lr_mult if is_head else 1.0)
                groups.append({"params": params, "lr": cfg.lr * scale, "weight_decay": g["weight_decay"]})
    log.info("layer decay %.2f: %d groups, lr scales %.3g..%.3g", cfg.layer_decay, len(groups),
             min(g["lr"] for g in groups) / cfg.lr, max(g["lr"] for g in groups) / cfg.lr)
    return groups


def linear_probe_init(student: StudentClassifier, frames: dict[str, pd.DataFrame], cfg: StudentConfig,
                      registry: ClassRegistry) -> None:
    dev = next(student.parameters()).device
    student.eval()
    feats = {}
    with torch.no_grad():
        for split in ("train", "val"):
            loader = eval_loader(frames[split], cfg.image_size, workers=cfg.workers)
            out = []
            for x, _, _ in loader:
                with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=cfg.amp):
                    out.append(student.features(to_unit(x, dev)).float().cpu().numpy())
            feats[split] = np.concatenate(out)
    y = frames["train"]["label"].to_numpy()
    layer = fit_probe(feats["train"], y, len(registry), torch.as_tensor(registry.group_ids), cfg.group_weight,
                      cfg.lp_weight_decay, class_log_prior(y, len(registry)))
    head = student.backbone.get_classifier()
    with torch.no_grad():
        head.weight.copy_(layer.weight)
        head.bias.copy_(layer.bias)
        val_logits = layer(torch.as_tensor(feats["val"])).numpy()
    y_val = frames["val"]["label"].to_numpy()
    log.info("LP init (wd %.0e): val macro-F1 %.4f, top-1 %.4f", cfg.lp_weight_decay,
             macro_f1(y_val, val_logits.argmax(1), len(registry)), float((val_logits.argmax(1) == y_val).mean()))


def run(cfg: StudentConfig, resume: bool = False) -> None:
    run_dir = MODELS / cfg.name
    start_run(run_dir, cfg)
    seed_everything(cfg.seed)
    dev = device()
    registry = ClassRegistry.load()
    frames = {s: load_index([s]) for s in ("train", *EVAL_SPLITS)}
    bank = torch.from_numpy(teacher_bank(cfg, frames["train"], len(registry), dev).copy())
    student = StudentClassifier(len(registry), cfg.arch, image_size=cfg.image_size,
                                drop_path_rate=cfg.drop_path_rate, backbone_size=cfg.backbone_size,
                                weights_file=cfg.weights_file).to(dev)
    if cfg.lp_init and not (resume and (run_dir / "last.pt").exists()):
        linear_probe_init(student, frames, cfg, registry)

    log_prior = class_log_prior(frames["train"]["label"].to_numpy(), len(registry)).to(dev)
    group_of_class = torch.as_tensor(registry.group_ids, device=dev)
    train = frames["train"]
    in_fall = in_fall_window(train)
    recolor = train["class"].isin([c for c in cfg.fall_recolor_classes.split(",") if c]).to_numpy() & ~in_fall
    weights = np.where(train["class"].isin(HARD_CLASSES), cfg.hard_pair_weight, 1.0)
    weights = np.where(train["class"].isin(FALL_PAIR) & in_fall, cfg.hard_fall_weight, weights)
    weights = torch.as_tensor(weights, dtype=torch.float32)
    log.info("recolour %d summer photos (p=%.2f); hard-pair weight on %d photos", int(recolor.sum()),
             cfg.fall_recolor_p, int((weights > 1).sum()))
    views = ViewBank(train, cfg.image_size, cfg.n_views, cfg.min_scale, cfg.seed, recolor, cfg.fall_recolor_p,
                     cfg.lowres_p, cfg.mosaic_p)
    sampler = ViewEpochSampler(len(frames["train"]), cfg.n_views, cfg.seed)
    loader = make_loader(views, cfg.batch_size, shuffle=True, workers=cfg.workers, drop_last=True, sampler=sampler)
    val_loader = eval_loader(frames["val"], cfg.image_size, workers=cfg.workers)
    steps_per_epoch = len(loader)
    total, warmup = cfg.epochs * steps_per_epoch, int(cfg.warmup_epochs * steps_per_epoch)
    opt = torch.optim.AdamW(param_groups(student, cfg))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: cosine_with_warmup(s, warmup, total))

    y_val = frames["val"]["label"].to_numpy()
    history, best_f1, bad, first_epoch = [], -1.0, 0, 0
    if resume and (run_dir / "last.pt").exists():
        ck = load_checkpoint(run_dir / "last.pt")
        student.load_state_dict(ck["model"])
        opt.load_state_dict(ck["opt"])
        sched.load_state_dict(ck["sched"])
        history, best_f1, bad, first_epoch = ck["history"], ck["best_f1"], ck["bad"], ck["epoch"] + 1
        log.info("resumed after epoch %d (best val macro-F1 %.4f)", ck["epoch"], best_f1)
    for epoch in range(first_epoch, cfg.epochs):
        if bad >= cfg.patience:
            break
        sampler.set_epoch(epoch)
        student.train()
        t0, sums = time.time(), {"loss": 0.0, "ce": 0.0, "kd": 0.0}
        for step, (x, y, k) in enumerate(loader):
            x, y = to_unit(x, dev), y.to(dev)
            t_logits = torch.log(bank[k // cfg.n_views, k % cfg.n_views].float().softmax(-1).mean(1)).to(dev)
            w = weights[k[:, 0] // cfg.n_views].to(dev)
            with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=cfg.amp):
                s_logits = student(x)
            s_logits = s_logits.float()
            species, group = hierarchical_ce_terms(s_logits, y, group_of_class, len(GROUPS), log_prior)
            ce_i = species + cfg.group_weight * group
            kd_i = distillation_kl_terms(s_logits, t_logits, cfg.kd_temperature)
            a = torch.full_like(ce_i, cfg.kd_weight)
            if cfg.kd_mask_teacher_errors:
                a = a * (t_logits.argmax(1) == y)
            loss = weighted_mean((1 - a) * ce_i + a * kd_i, w)
            ce, kd = weighted_mean(ce_i, w), weighted_mean(kd_i, w)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            if cfg.grad_clip > 0:
                torch.nn.utils.clip_grad_norm_(student.parameters(), cfg.grad_clip)
            opt.step()
            sched.step()
            for name, v in (("loss", loss), ("ce", ce), ("kd", kd)):
                sums[name] += v.item()
            if step % 100 == 0:
                log.info("epoch %d step %d/%d loss %.4f ce %.4f kd %.4f lr %.2e (%.0f img/s)", epoch, step,
                         steps_per_epoch, loss.item(), ce.item(), kd.item(), sched.get_last_lr()[0],
                         (step + 1) * cfg.batch_size / (time.time() - t0))
        val_logits = predict_logits(student, val_loader, amp=False)
        f1 = macro_f1(y_val, val_logits.argmax(1), len(registry))
        history.append({"epoch": epoch, **{k: v / steps_per_epoch for k, v in sums.items()}, "val_macro_f1": f1,
                        "val_top1": float((val_logits.argmax(1) == y_val).mean()), "minutes": (time.time() - t0) / 60})
        log.info("epoch %d: %s", epoch, history[-1])
        write_json(run_dir / "history.json", history)
        state = {k: v.detach().cpu().contiguous() for k, v in student.state_dict().items()}
        if f1 > best_f1:
            best_f1, bad = f1, 0
            save_file(state, run_dir / "best.safetensors")
        else:
            bad += 1
        save_checkpoint(run_dir / "last.pt", model=state, opt=opt.state_dict(), sched=sched.state_dict(),
                        epoch=epoch, history=history, best_f1=best_f1, bad=bad)
        if bad >= cfg.patience:
            log.info("early stop after epoch %d (best val macro-F1 %.4f)", epoch, best_f1)

    predict_splits(cfg, frames, registry, dev)


def predict_splits(cfg: StudentConfig, frames: dict[str, pd.DataFrame], registry: ClassRegistry,
                   dev: torch.device) -> None:
    student = load_student(dev, cfg.name)
    logits = {s: predict_logits(student, eval_loader(frames[s], cfg.image_size, workers=cfg.workers), amp=False)
              for s in EVAL_SPLITS}
    save_split_predictions(cfg.name, {s: frames[s] for s in EVAL_SPLITS}, logits, registry)


def main() -> None:
    ap = argparse.ArgumentParser()
    for f, default in asdict(StudentConfig()).items():
        if isinstance(default, bool):
            ap.add_argument(f"--{f.replace('_', '-')}", action=argparse.BooleanOptionalAction, default=default)
        else:
            ap.add_argument(f"--{f.replace('_', '-')}", type=type(default), default=default)
    ap.add_argument("--resume", action="store_true", help="continue from <name>/last.pt")
    args = ap.parse_args()
    setup_logging()
    cfg = StudentConfig(**{f: getattr(args, f) for f in asdict(StudentConfig())})
    run(cfg, resume=args.resume)


if __name__ == "__main__":
    main()
