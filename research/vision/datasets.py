from __future__ import annotations

import math
from collections.abc import Iterator, Sequence

import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset, Sampler
from torchvision.transforms import InterpolationMode
from torchvision.transforms import v2 as T
from torchvision.transforms.v2 import functional as TF

from common import INDEX_PATH, REPO, SPLITS, check_batch

BICUBIC = InterpolationMode.BICUBIC


def eval_transform(size: int) -> T.Compose:
    return T.Compose([T.Resize(size, interpolation=BICUBIC, antialias=True), T.CenterCrop(size), T.PILToTensor()])


def train_transform(size: int, min_scale: float = 0.35) -> T.Compose:
    return T.Compose([
        T.RandomResizedCrop(size, scale=(min_scale, 1.0), interpolation=BICUBIC, antialias=True),
        T.RandomHorizontalFlip(),
        T.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.15),
        T.PILToTensor(),
    ])


class ImageFrame(Dataset):
    def __init__(self, frame: pd.DataFrame, transform: T.Compose, path_col: str = "cache_path"):
        self.paths = [str(REPO / p) for p in frame[path_col]]
        self.labels = torch.as_tensor(frame["label"].to_numpy(np.int64))
        self.transform = transform

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, i: int) -> tuple[torch.Tensor, torch.Tensor, int]:
        with Image.open(self.paths[i]) as im:
            x = self.transform(im.convert("RGB"))
        return x, self.labels[i], i


class ViewBank(Dataset):
    def __init__(self, frame: pd.DataFrame, size: int, n_views: int, min_scale: float = 0.35, seed: int = 0,
                 recolor: np.ndarray | None = None, recolor_p: float = 0.0, lowres_p: float = 0.0,
                 mosaic_p: float = 0.0):
        self.paths = [str(REPO / p) for p in frame["cache_path"]]
        labels = frame["label"].to_numpy(np.int64)
        self.labels = torch.as_tensor(labels)
        self.size, self.n_views, self.min_scale, self.seed = size, n_views, min_scale, seed
        self.recolor = np.zeros(len(self.paths), bool) if recolor is None else recolor
        self.recolor_p, self.lowres_p, self.mosaic_p = recolor_p, lowres_p, mosaic_p
        self.by_class = {c: np.flatnonzero(labels == c) for c in np.unique(labels)}

    def __len__(self) -> int:
        return len(self.paths) * self.n_views

    def _params(self, i: int, v: int, width: int, height: int):
        rng = np.random.default_rng([self.seed, i, v])
        for _ in range(10):
            area = width * height * rng.uniform(self.min_scale, 1.0)
            ratio = math.exp(rng.uniform(math.log(3 / 4), math.log(4 / 3)))
            w, h = round(math.sqrt(area * ratio)), round(math.sqrt(area / ratio))
            if 0 < w <= width and 0 < h <= height:
                box = (int(rng.integers(0, height - h + 1)), int(rng.integers(0, width - w + 1)), h, w)
                break
        else:
            side = min(width, height)
            box = ((height - side) // 2, (width - side) // 2, side, side)
        factors = (rng.uniform(0.75, 1.25), rng.uniform(0.75, 1.25), rng.uniform(0.85, 1.15))
        return box, rng.random() < 0.5, factors, rng.permutation(3)

    def _view(self, i: int, v: int) -> Image.Image:
        with Image.open(self.paths[i]) as im:
            img = im.convert("RGB")
        (top, left, h, w), flip, factors, order = self._params(i, v, *img.size)
        x = TF.resized_crop(img, top, left, h, w, [self.size, self.size], interpolation=BICUBIC, antialias=True)
        if flip:
            x = TF.horizontal_flip(x)
        jitter = (TF.adjust_brightness, TF.adjust_contrast, TF.adjust_saturation)
        for j in order:
            x = jitter[j](x, factors[j])
        if self.recolor[i] and self.recolor_p > 0:
            rng = np.random.default_rng([self.seed, i, v, 1])
            if rng.random() < self.recolor_p:
                x = fall_recolor(x, rng)
        return x

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        epoch, k = divmod(index, len(self))
        i, v = divmod(k, self.n_views)
        x = self._view(i, v)
        sources = [k] * 4
        rng = np.random.default_rng([self.seed, i, v, 2, epoch])
        if rng.random() < self.mosaic_p:
            half = self.size // 2
            canvas = Image.new("RGB", (self.size, self.size))
            others = rng.choice(self.by_class[int(self.labels[i])], 3)
            sources = [k] + [int(j) * self.n_views + int(rng.integers(self.n_views)) for j in others]
            for slot, src in enumerate(sources):
                tile = x if slot == 0 else self._view(*divmod(src, self.n_views))
                canvas.paste(tile.resize((half, half), Image.Resampling.BILINEAR), ((slot % 2) * half, (slot // 2) * half))
            x = canvas
        elif rng.random() < self.lowres_p:
            small = max(32, round(self.size * rng.uniform(0.3, 0.6)))
            x = x.resize((small, small), Image.Resampling.BILINEAR).resize((self.size, self.size),
                                                                           Image.Resampling.BILINEAR)
        return TF.pil_to_tensor(x), self.labels[i], torch.as_tensor(sources)


def fall_recolor(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    hsv = np.asarray(img.convert("HSV")).astype(np.float32)
    h, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    green = (h >= 45) & (h <= 120) & (sat >= 50) & (val >= 40)
    target = rng.uniform(0.0, 22.0)
    hsv[..., 0] = np.where(green, (target + 0.15 * (h - 80.0)) % 256, h)
    hsv[..., 1] = np.where(green, np.clip(sat * rng.uniform(1.0, 1.3), 0, 255), sat)
    return Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB")


class ViewEpochSampler(Sampler[int]):
    def __init__(self, n_photos: int, n_views: int, seed: int):
        self.n_photos, self.n_views, self.seed, self.epoch = n_photos, n_views, seed, 0
        self.offset = np.random.default_rng([seed, n_photos]).integers(0, n_views, n_photos)

    def set_epoch(self, epoch: int) -> None:
        self.epoch = epoch

    def __iter__(self) -> Iterator[int]:
        order = np.random.default_rng([self.seed, self.epoch]).permutation(self.n_photos)
        views = (self.epoch + self.offset[order]) % self.n_views
        return iter((order * self.n_views + views + self.epoch * self.n_photos * self.n_views).tolist())

    def __len__(self) -> int:
        return self.n_photos


class EpochSampler(Sampler[int]):
    def __init__(self, n: int, seed: int):
        self.n, self.seed, self.epoch = n, seed, 0

    def set_epoch(self, epoch: int) -> None:
        self.epoch = epoch

    def __iter__(self):
        return iter(np.random.default_rng([self.seed, self.epoch]).permutation(self.n).tolist())

    def __len__(self) -> int:
        return self.n


def make_loader(ds: Dataset, batch_size: int, shuffle: bool, workers: int = 10, drop_last: bool = False,
                seed: int = 0, sampler: Sampler | None = None) -> DataLoader:
    if sampler is None and shuffle:
        sampler = EpochSampler(len(ds), seed)
    return DataLoader(
        ds, batch_size=check_batch(batch_size), sampler=sampler,
        num_workers=workers, drop_last=drop_last,
        persistent_workers=workers > 0, prefetch_factor=4 if workers > 0 else None,
    )


def to_unit(x: torch.Tensor, device: torch.device) -> torch.Tensor:
    return x.to(device, non_blocking=True).float().div_(255.0)


def load_index(splits: Sequence[str] = SPLITS) -> pd.DataFrame:
    df = pd.read_parquet(INDEX_PATH)
    return df[df["split"].isin(splits)].reset_index(drop=True)
