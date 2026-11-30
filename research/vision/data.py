from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyproj
import shapely
from PIL import Image, ImageOps

from common import (
    IMAGE_CACHE, INDEX_PATH, MA_TOWNS, PROCESSED, RAW_INAT, REPO, SPLITS, VISION,
    ClassRegistry, log, setup_logging, write_json,
)

LIFE_STAGE = {2: "adult", 3: "teneral", 4: "pupa", 5: "nymph", 6: "larva", 7: "egg", 8: "juvenile", 16: "subimago"}
FLOWERS_FRUITS = {13: "flowers", 14: "fruits_or_seeds", 15: "flower_buds", 21: "no_flowers_or_fruits"}
LEAVES = {37: "breaking_leaf_buds", 38: "green_leaves", 39: "colored_leaves", 40: "no_live_leaves"}
ATTR_LIFE_STAGE, ATTR_FLOWERS_FRUITS, ATTR_LEAVES = "1", "12", "36"

TRAIN_SPLITS = ("train", "val", "cal")


@dataclass
class DataConfig:
    block_deg: float = 0.5
    border_buffer_km: float = 10.0
    split_fracs: tuple[float, float, float] = (0.65, 0.15, 0.20)
    split_trials: int = 200
    anneal_steps: int = 20000
    min_val_count: int = 50
    min_cal_count: int = 100
    min_short_side: int = 128
    cache_short_side: int = 320
    dhash_max_dist: int = 4
    thumb_max_l1: float = 10.0
    seed: int = 20261012
    workers: int = 16


def load_meta(registry: ClassRegistry, allow_partial: bool) -> pd.DataFrame:
    meta_dir = RAW_INAT / "meta"
    done = [k for k in registry.keys if (meta_dir / f"{k}.done").exists()]
    missing = sorted(set(registry.keys) - set(done))
    if missing and not allow_partial:
        raise SystemExit(f"{len(missing)} classes not downloaded yet (e.g. {missing[:3]}); use --allow-partial")
    if missing:
        log.warning("partial index: %d/%d classes", len(done), len(registry))
    rows = [json.loads(line) for k in done for line in (meta_dir / f"{k}.jsonl").open()]
    df = pd.DataFrame(rows)
    df["label"] = df["class"].map({k: i for i, k in enumerate(registry.keys)}).astype("int16")
    ext = df["photo_url"].str.rsplit(".", n=1).str[-1].str.lower()
    df["path"] = "data/raw/inat/images/" + df["photo_id"].astype(str) + "." + ext
    df["cache_path"] = str(IMAGE_CACHE.relative_to(REPO)) + "/" + df["photo_id"].astype(str) + ".jpg"
    date = pd.to_datetime(df["observed_on"], errors="coerce")
    df["date"] = date.dt.date
    df["year"] = date.dt.year.astype("Int16")
    df["doy"] = date.dt.dayofyear.astype("Int16")
    df = df.rename(columns={"user_id": "observer"})
    df = pd.concat([df, parse_annotations(df["annotations"])], axis=1)
    df["annotations"] = df["annotations"].map(json.dumps)
    return df


def parse_annotations(ann: pd.Series) -> pd.DataFrame:
    def attr(a: dict, key: str, vocab: dict[int, str]) -> str | None:
        v = a.get(key)
        return vocab.get(int(v)) if v is not None else None

    flowers = ann.map(lambda a: attr(a, ATTR_FLOWERS_FRUITS, FLOWERS_FRUITS))
    leaves = ann.map(lambda a: attr(a, ATTR_LEAVES, LEAVES))
    return pd.DataFrame({
        "life_stage": ann.map(lambda a: attr(a, ATTR_LIFE_STAGE, LIFE_STAGE)),
        "flowers_fruits": flowers,
        "leaves": leaves,
        "fruiting": flowers.map(lambda v: None if v is None else v == "fruits_or_seeds").astype("boolean"),
        "colored_leaves": leaves.map(lambda v: None if v is None else v == "colored_leaves").astype("boolean"),
    }, index=ann.index)


def dhash64(img: Image.Image) -> int:
    g = np.asarray(img.convert("L").resize((9, 8), Image.Resampling.BILINEAR), dtype=np.int16)
    return int(np.packbits((g[:, 1:] > g[:, :-1]).ravel()).view(">u8")[0])


def _prepare_one(task: tuple[int, str, str, int]) -> dict:
    photo_id, src, dst, short = task
    out = {"photo_id": photo_id, "ok": False, "width": 0, "height": 0, "dhash": 0, "thumb": b"", "error": None}
    try:
        with Image.open(src) as im:
            out["width"], out["height"] = im.size
            scale = short / min(im.size)
            if im.format == "JPEG" and scale < 1:
                im.draft("RGB", (int(im.size[0] * scale) + 1, int(im.size[1] * scale) + 1))
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.load()
        out["dhash"] = dhash64(im)
        out["thumb"] = im.resize((8, 8), Image.Resampling.BOX).tobytes()
        if min(im.size) > short:
            w, h = im.size
            s = short / min(w, h)
            im = im.resize((round(w * s), round(h * s)), Image.Resampling.BICUBIC)
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, "JPEG", quality=93)
        out["ok"] = True
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    return out


def prepare_images(df: pd.DataFrame, cfg: DataConfig) -> pd.DataFrame:
    stats_path = PROCESSED / "image_stats.parquet"
    stats = pd.read_parquet(stats_path) if stats_path.exists() else pd.DataFrame(
        columns=["photo_id", "ok", "width", "height", "dhash", "thumb", "error"])
    done = set(stats["photo_id"].tolist())
    todo = df[~df["photo_id"].isin(done)].drop_duplicates("photo_id")
    exists = todo["path"].map(lambda p: (REPO / p).exists()).astype(bool)
    todo = todo[exists]
    log.info("prepare: %d cached, %d to process, %d not downloaded yet",
             len(done), len(todo), int((~exists).sum()))
    if len(todo):
        tasks = [(int(r.photo_id), str(REPO / r.path), str(REPO / r.cache_path), cfg.cache_short_side)
                 for r in todo.itertuples()]
        with ProcessPoolExecutor(cfg.workers) as pool:
            new = pd.DataFrame(list(pool.map(_prepare_one, tasks, chunksize=64)))
        new["dhash"] = new["dhash"].astype("uint64")
        stats = pd.concat([stats.astype(new.dtypes.to_dict()), new], ignore_index=True) if len(stats) else new
        stats.to_parquet(stats_path, index=False)
        log.info("prepare: %d decode failures", int((~new["ok"]).sum()))
    return df.merge(stats, on="photo_id", how="left")


def near_duplicate_clusters(hashes: np.ndarray, thumbs: np.ndarray, max_dist: int, max_l1: float,
                            chunk: int = 512) -> np.ndarray:
    n = len(hashes)
    parent = np.arange(n)

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for s in range(0, n, chunk):
        d = np.bitwise_count(hashes[s:s + chunk, None] ^ hashes[None, :])
        ii, jj = np.nonzero(d <= max_dist)
        for i, j in zip(ii + s, jj):
            if i < j and np.abs(thumbs[i] - thumbs[j]).mean() <= max_l1:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[max(ri, rj)] = min(ri, rj)
    return np.array([find(i) for i in range(n)])


def dedupe(df: pd.DataFrame, cfg: DataConfig) -> pd.DataFrame:
    df = df.copy()
    df["exclude_reason"] = None
    df.loc[~df["ok"].fillna(False).astype(bool), "exclude_reason"] = "missing_or_undecodable"
    small = (df[["width", "height"]].min(axis=1) < cfg.min_short_side) & df["exclude_reason"].isna()
    df.loc[small, "exclude_reason"] = "too_small"
    no_loc = (df["lat"].isna() | df["lng"].isna()) & df["exclude_reason"].isna()
    df.loc[no_loc, "exclude_reason"] = "no_location"

    for key in ("photo_id", "obs_id"):
        n_labels = df.groupby(key)["label"].transform("nunique")
        df.loc[(n_labels > 1) & df["exclude_reason"].isna(), "exclude_reason"] = f"conflicting_{key}"
        dup = df.duplicated(key, keep="first") & df["exclude_reason"].isna()
        df.loc[dup, "exclude_reason"] = f"duplicate_{key}"

    live = df.index[df["exclude_reason"].isna()]
    thumbs = np.stack([np.frombuffer(t, np.uint8) for t in df.loc[live, "thumb"]]).astype(np.float32)
    cluster = near_duplicate_clusters(df.loc[live, "dhash"].to_numpy(np.uint64), thumbs,
                                      cfg.dhash_max_dist, cfg.thumb_max_l1)
    df.loc[live, "dup_cluster"] = df.loc[live, "photo_id"].to_numpy()[cluster]
    grp = df.loc[live].groupby("dup_cluster")
    conflicting = grp["label"].transform("nunique") > 1
    df.loc[live[conflicting.to_numpy()], "exclude_reason"] = "near_duplicate_conflict"
    keep_first = df.loc[live].sort_values("photo_id").duplicated("dup_cluster", keep="first")
    redundant = keep_first[keep_first].index.difference(df.index[df["exclude_reason"].notna()])
    df.loc[redundant, "exclude_reason"] = "near_duplicate"
    n_clusters = int((grp.size() > 1).sum())
    log.info("dedupe: %d near-duplicate clusters; exclusions so far %s",
             n_clusters, df["exclude_reason"].value_counts().to_dict())
    return df


def massachusetts_geometry() -> tuple[shapely.Geometry, shapely.Geometry]:
    towns = json.loads(MA_TOWNS.read_text())["features"]
    ma = shapely.union_all([shapely.make_valid(shapely.geometry.shape(f["geometry"])) for f in towns])
    to_m = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:26986", always_xy=True)
    return ma, shapely.transform(ma, lambda xy: np.column_stack(to_m.transform(xy[:, 0], xy[:, 1])))


def locate(df: pd.DataFrame, cfg: DataConfig) -> pd.DataFrame:
    ma, ma_m = massachusetts_geometry()
    shapely.prepare(ma)
    lng, lat = df["lng"].to_numpy(float), df["lat"].to_numpy(float)
    ok = np.isfinite(lng) & np.isfinite(lat)
    in_ma = np.zeros(len(df), bool)
    in_ma[ok] = shapely.contains_xy(ma, lng[ok], lat[ok])
    to_m = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:26986", always_xy=True)
    x, y = to_m.transform(lng, lat)
    near = np.zeros(len(df), bool)
    buffered = ma_m.buffer(cfg.border_buffer_km * 1000.0)
    shapely.prepare(buffered)
    near[ok] = shapely.contains_xy(buffered, x[ok], y[ok]) & ~in_ma[ok]
    df = df.copy()
    df["in_ma"], df["near_ma"] = in_ma, near
    df["block"] = (np.floor(df["lat"] / cfg.block_deg).astype("Int32").astype(str) + "_"
                   + np.floor(df["lng"] / cfg.block_deg).astype("Int32").astype(str))
    return df


class SplitObjective:
    def __init__(self, pool: pd.DataFrame, cfg: DataConfig):
        self.blocks, self.blk = np.unique(pool["block"].to_numpy(), return_inverse=True)
        _, self.obs = np.unique(pool["observer"].to_numpy(), return_inverse=True)
        self.lab = pool["label"].to_numpy(np.int64)
        self.n_obs, self.n_cls = self.obs.max() + 1, int(self.lab.max()) + 1
        self.block_sizes = np.bincount(self.blk)
        self.cfg = cfg

    def evaluate(self, assign: np.ndarray) -> tuple[float, np.ndarray, dict]:
        cfg = self.cfg
        split = assign[self.blk]
        owner = np.bincount(self.obs * 3 + split, minlength=self.n_obs * 3).reshape(self.n_obs, 3).argmax(1)
        keep = split == owner[self.obs]
        ct = np.bincount(self.lab[keep] * 3 + split[keep], minlength=self.n_cls * 3).reshape(self.n_cls, 3)
        present = ct.sum(1) > 0
        class_frac = ct[present] / ct[present].sum(1, keepdims=True)
        imbalance = 0.5 * np.abs(class_frac - np.asarray(cfg.split_fracs)).sum(1).mean()
        dropped = 1.0 - keep.mean()
        shortfall = (np.maximum(0, cfg.min_val_count - ct[present, 1]).sum()
                     + np.maximum(0, cfg.min_cal_count - ct[present, 2]).sum())
        score = dropped + imbalance + 10.0 * shortfall / (present.sum() * cfg.min_cal_count)
        diag = {"dropped_frac": float(dropped), "imbalance_tv": float(imbalance), "shortfall": int(shortfall),
                "min_val_class_count": int(ct[present, 1].min()), "min_cal_class_count": int(ct[present, 2].min())}
        return float(score), np.where(keep, split, -1), diag


def search_split(obj: SplitObjective, cfg: DataConfig) -> tuple[np.ndarray, dict]:
    rng = np.random.default_rng(cfg.seed)
    target = np.asarray(cfg.split_fracs) * obj.block_sizes.sum()
    best_assign, best_score = None, np.inf
    for _ in range(cfg.split_trials):
        filled, assign = np.zeros(3), np.zeros(len(obj.blocks), np.int64)
        for b in rng.permutation(len(obj.blocks)):
            k = int(np.argmax(target - filled))
            assign[b] = k
            filled[k] += obj.block_sizes[b]
        score = obj.evaluate(assign)[0]
        if score < best_score:
            best_assign, best_score = assign, score
    assign, score = best_assign.copy(), best_score
    temps = np.geomspace(0.02, 1e-4, cfg.anneal_steps)
    for temp in temps:
        b, k = rng.integers(len(obj.blocks)), rng.integers(3)
        if k == assign[b]:
            continue
        cand = assign.copy()
        cand[b] = k
        cand_score = obj.evaluate(cand)[0]
        if cand_score < score or rng.random() < np.exp((score - cand_score) / temp):
            assign, score = cand, cand_score
            if score < best_score:
                best_assign, best_score = assign.copy(), score
    _, split, diag = obj.evaluate(best_assign)
    return split, diag | {"score": best_score, "feasible": diag["shortfall"] == 0}


def assign_splits(df: pd.DataFrame, cfg: DataConfig) -> tuple[pd.DataFrame, dict]:
    df = df.copy()
    live = df["exclude_reason"].isna()
    df.loc[live & df["in_ma"], "split"] = "test"
    ma_observers = set(df.loc[live & df["in_ma"], "observer"])
    df.loc[live & ~df["in_ma"] & df["near_ma"], "exclude_reason"] = "ma_border_buffer"
    live = df["exclude_reason"].isna()
    df.loc[live & ~df["in_ma"] & df["observer"].isin(ma_observers), "exclude_reason"] = "ma_observer"
    pool_idx = df.index[df["exclude_reason"].isna() & ~df["in_ma"]]
    split, diag = search_split(SplitObjective(df.loc[pool_idx], cfg), cfg)
    if not diag["feasible"]:
        log.warning("split search left a per-class shortfall of %d photos", diag["shortfall"])
    df.loc[pool_idx, "split"] = np.where(split >= 0, np.array(TRAIN_SPLITS, dtype=object)[np.maximum(split, 0)], None)
    df.loc[pool_idx[split < 0], "exclude_reason"] = "observer_disjointness"
    df.loc[df["exclude_reason"].notna(), "split"] = "excluded"
    return df, diag


def summarize(df: pd.DataFrame, registry: ClassRegistry, search: dict, cfg: DataConfig) -> dict:
    ct = pd.crosstab(df["class"], df["split"]).reindex(index=list(registry.keys), columns=[*SPLITS, "excluded"],
                                                       fill_value=0)
    ct.insert(0, "group", list(registry.groups))
    out_dir = VISION / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    ct.to_csv(out_dir / "split_class_counts.csv")
    used = df[df["split"].isin(SPLITS)]
    observers = {s: set(used.loc[used["split"] == s, "observer"]) for s in SPLITS}
    blocks = {s: set(used.loc[used["split"] == s, "block"]) for s in TRAIN_SPLITS}
    leaks = {
        "observer_overlap": {f"{a}-{b}": len(observers[a] & observers[b])
                             for i, a in enumerate(SPLITS) for b in SPLITS[i + 1:]},
        "block_overlap": {f"{a}-{b}": len(blocks[a] & blocks[b])
                          for i, a in enumerate(TRAIN_SPLITS) for b in TRAIN_SPLITS[i + 1:]},
    }
    summary = {
        "n_records": len(df),
        "split_sizes": used["split"].value_counts().reindex(SPLITS).to_dict(),
        "excluded": df["exclude_reason"].value_counts().to_dict(),
        "n_observers": {s: len(v) for s, v in observers.items()},
        "n_blocks": {s: len(v) for s, v in blocks.items()},
        "group_counts": pd.crosstab(used["group"], used["split"]).to_dict(),
        "leakage_checks": leaks,
        "split_search": search,
        "config": asdict(cfg),
    }
    write_json(out_dir / "split_summary.json", summary)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-partial", action="store_true", help="index only the classes downloaded so far")
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()
    setup_logging(PROCESSED / "logs" / "data.log")
    cfg = DataConfig(workers=args.workers)
    registry = ClassRegistry.load()

    df = load_meta(registry, args.allow_partial)
    log.info("index: %d records, %d classes", len(df), df["class"].nunique())
    df = prepare_images(df, cfg)
    df = dedupe(df, cfg)
    df = locate(df, cfg)
    df, search = assign_splits(df, cfg)
    summary = summarize(df, registry, search, cfg)
    df.to_parquet(INDEX_PATH, index=False)
    log.info("wrote %s", INDEX_PATH)
    log.info("split sizes %s", summary["split_sizes"])
    log.info("excluded %s", summary["excluded"])
    log.info("leakage checks %s", summary["leakage_checks"])
    log.info("split search %s", summary["split_search"])


if __name__ == "__main__":
    main()
