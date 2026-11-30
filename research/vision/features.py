from __future__ import annotations

import argparse
import time

import numpy as np
import pandas as pd
import torch

from common import FEATURES, device, log, setup_logging
from datasets import ImageFrame, eval_transform, load_index, make_loader, to_unit
from models import BioCLIPClassifier, load_bioclip

SHARDS = FEATURES / "bioclip2"
EMBED_DIM = 768


def load_cache() -> dict[str, np.ndarray]:
    parts = []
    for path in sorted(SHARDS.glob("shard_*.npz")):
        with np.load(path) as z:
            parts.append({k: z[k] for k in z.files})
    if not parts:
        return {"photo_id": np.zeros(0, np.int64), "center": np.zeros((0, EMBED_DIM), np.float16),
                "flip": np.zeros((0, EMBED_DIM), np.float16)}
    return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}


def features_for(photo_ids: np.ndarray, views: tuple[str, ...] = ("center", "flip")) -> dict[str, np.ndarray]:
    cache = load_cache()
    pos = pd.Index(cache["photo_id"]).get_indexer(photo_ids)
    if (pos < 0).any():
        raise KeyError(f"{int((pos < 0).sum())} photos have no cached features; run features.py")
    return {v: cache[v][pos].astype(np.float32) for v in views}


@torch.no_grad()
def embed_frame(model: BioCLIPClassifier, frame: pd.DataFrame, batch_size: int, workers: int
                ) -> tuple[np.ndarray, np.ndarray]:
    dev = next(model.parameters()).device
    loader = make_loader(ImageFrame(frame, eval_transform(model.image_size)), batch_size, shuffle=False,
                         workers=workers)
    center, flip = [], []
    for x, _, _ in loader:
        x = to_unit(x, dev)
        with torch.autocast(dev.type, dtype=torch.bfloat16):
            center.append(model.embed(x).float().cpu().numpy().astype(np.float16))
            flip.append(model.embed(x.flip(-1)).float().cpu().numpy().astype(np.float16))
    return np.concatenate(center), np.concatenate(flip)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch-size", type=int, default=128)
    ap.add_argument("--shard-size", type=int, default=8192)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--limit", type=int, default=None, help="embed at most this many new photos (smoke tests)")
    args = ap.parse_args()
    setup_logging()
    frame = load_index()
    cached = load_cache()["photo_id"]
    todo = frame[~frame["photo_id"].isin(cached)].drop_duplicates("photo_id").head(args.limit)
    log.info("feature cache: %d cached, %d to embed", len(cached), len(todo))
    if todo.empty:
        return
    clip, _ = load_bioclip()
    model = BioCLIPClassifier(clip.visual, head=torch.nn.Identity()).to(device()).eval()
    SHARDS.mkdir(parents=True, exist_ok=True)
    next_id = len(list(SHARDS.glob("shard_*.npz")))
    t0 = time.time()
    for start in range(0, len(todo), args.shard_size):
        part = todo.iloc[start:start + args.shard_size]
        center, flip = embed_frame(model, part, args.batch_size, args.workers)
        np.savez(SHARDS / f"shard_{next_id:04d}.npz", photo_id=part["photo_id"].to_numpy(np.int64),
                 center=center, flip=flip)
        next_id += 1
        done = start + len(part)
        log.info("embedded %d/%d (%.0f img/s)", done, len(todo), done / (time.time() - t0))


if __name__ == "__main__":
    main()
