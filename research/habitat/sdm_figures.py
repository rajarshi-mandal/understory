from __future__ import annotations

import geopandas as gpd
import matplotlib
import numpy as np
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

import sdm_common as C
import sdm_data as D

matplotlib.use("Agg")
INK, PAPER, FOG = C.INK, C.PAPER, C.FOG
TEXT2 = C.CHART["text_secondary"]
DPI = 200


def _font() -> str:
    names = {f.name for f in font_manager.fontManager.ttflist}
    return next((f for f in ("Inter", "Helvetica Neue", "Helvetica", "Arial") if f in names), "DejaVu Sans")


def rc() -> dict:
    return {"font.family": _font(), "font.size": 8.5, "text.color": INK, "axes.edgecolor": FOG,
            "axes.labelcolor": TEXT2, "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.facecolor": PAPER,
            "figure.facecolor": PAPER, "savefig.facecolor": PAPER, "axes.grid": True, "grid.color": FOG,
            "grid.linewidth": 0.7, "grid.linestyle": "-", "axes.spines.top": False, "axes.spines.right": False,
            "axes.spines.left": False, "axes.spines.bottom": True, "axes.linewidth": 0.8,
            "xtick.major.size": 0, "ytick.major.size": 0, "axes.titlesize": 9.5, "axes.titleweight": "semibold",
            "axes.titlecolor": INK, "axes.titlelocation": "left", "legend.frameon": False,
            "lines.linewidth": 2, "lines.solid_capstyle": "round", "lines.solid_joinstyle": "round"}


def ramp(s: str) -> LinearSegmentedColormap:
    return LinearSegmentedColormap.from_list(s, [PAPER, C.SPECIES_COLOR[s], C.SPECIES_DEEP[s]])


WEB_DIR = C.FIG_DIR / "web"
SITE_FONTS = C.REPO / "data/processed/regional/sources/fonts"


def web_rc() -> dict:
    files = sorted(SITE_FONTS.glob("Inter-*.ttf"))
    for path in files:
        font_manager.fontManager.addfont(str(path))
    return {**rc(), "axes.grid": False, "font.size": 9.5, **({"font.family": "Inter"} if files else {})}


def save_web(fig: Figure, name: str) -> None:
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(WEB_DIR / name, dpi=DPI, bbox_inches="tight", pad_inches=0.12)
    print(f"  figures/web/{name}")


def _bare(ax) -> None:
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)


def town_maps_web(data: D.Data) -> None:
    import rasterio
    from matplotlib.ticker import FuncFormatter
    town = C.town_boundary()
    zone = C.zone()
    with matplotlib.rc_context(web_rc()):
        fig = Figure(figsize=(7.6, 9.4))
        axes = fig.subplots(2, 2)
        for ax, s in zip(axes.flat, C.SPECIES):
            with rasterio.open(C.TOWN_DIR / f"suit_{s}.tif") as src:
                lvl = src.overviews(1)
                f = lvl[min(1, len(lvl) - 1)] if lvl else 1
                arr = src.read(1, out_shape=(src.height // f, src.width // f))
                b = src.bounds
            im = ax.imshow(arr, extent=(b.left, b.right, b.bottom, b.top), cmap=ramp(s), vmin=0, vmax=1)
            for poly, lw in ((town, 1.0), (zone, 0.6)):
                for part in getattr(poly, "geoms", [poly]):
                    xs, ys = part.exterior.xy
                    ax.plot(xs, ys, color=INK, lw=lw, alpha=0.8)
            P = data.presence[s]
            ax.plot(P["x"], P["y"], "o", ms=3.2, color=INK, mec=PAPER, mew=0.6)
            _bare(ax)
            ax.set_aspect("equal")
            ax.set_title(C.SPECIES_LABEL[s], loc="left", fontsize=11, pad=19)
            ax.text(0, 1.012, f"{len(P)} presence sites", transform=ax.transAxes, va="bottom", fontsize=9,
                    color=TEXT2)
            cb = fig.colorbar(im, ax=ax, orientation="horizontal", fraction=0.035, pad=0.025, aspect=30,
                              ticks=[0, 0.5, 1])
            cb.outline.set_visible(False)
            cb.ax.tick_params(labelsize=8, length=0, pad=3)
            cb.ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        fig.subplots_adjust(left=0.01, right=0.99, top=0.95, bottom=0.03, wspace=0.08, hspace=0.16)
        save_web(fig, "town_suitability.png")


def demo_map_web(data: D.Data, pid: str = "turning-mill-pond") -> None:
    import textwrap
    props = gpd.read_file(C.OUT / "properties.geojson").to_crs(C.CRS_WORK)
    trails = gpd.read_file(C.OUT / "trails.geojson").to_crs(C.CRS_WORK)
    g, _ = C.demo_grid(pid)
    learned = np.load(C.SDM_OUT / f"{pid}.npz")
    rules = np.load(C.HABITAT_DIR / f"{pid}.npz")
    x0, y1, x1, y0 = g.bounds
    extent = (x0, x1, y1, y0)
    geom = props.loc[props["id"] == pid, "geometry"].iloc[0]
    tr = trails[trails.intersects(geom.buffer(400))]
    label_w, map_w, gap = 1.0, 3.2, 0.12
    map_h = map_w * g.height / g.width
    width = label_w + 2 * map_w + gap
    height = 0.32 + len(C.SPECIES) * map_h + (len(C.SPECIES) - 1) * gap
    with matplotlib.rc_context(web_rc()):
        fig = Figure(figsize=(width, height))
        axes = fig.subplots(len(C.SPECIES), 2, gridspec_kw={"wspace": gap / map_w, "hspace": gap / map_h})
        fig.subplots_adjust(left=label_w / width, right=1, bottom=0, top=1 - 0.32 / height)
        for i, s in enumerate(C.SPECIES):
            P = data.presence[s]
            inside = (P["x"] >= x0) & (P["x"] <= x1) & (P["y"] >= y1) & (P["y"] <= y0)
            for j, arr in enumerate((rules[f"suitability_{s}"], learned[f"suit_{s}"])):
                ax = axes[i, j]
                ax.imshow(arr, extent=extent, cmap=ramp(s), vmin=0, vmax=1, interpolation="nearest")
                for line in tr.geometry:
                    for part in getattr(line, "geoms", [line]):
                        xs, ys = part.xy
                        ax.plot(xs, ys, color=INK, lw=0.6, alpha=0.55)
                for part in getattr(geom, "geoms", [geom]):
                    xs, ys = part.exterior.xy
                    ax.plot(xs, ys, color=INK, lw=1.2)
                ax.plot(P.loc[inside, "x"], P.loc[inside, "y"], "o", ms=5.5, color=INK, mec=PAPER, mew=1.2)
                ax.set_xlim(x0, x1)
                ax.set_ylim(y1, y0)
                _bare(ax)
            box = axes[i, 0].get_position()
            fig.text(0, (box.y0 + box.y1) / 2, textwrap.fill(C.SPECIES_LABEL[s], 11), ha="left", va="center",
                     fontsize=10.5, fontweight="semibold", linespacing=1.25)
        for ax, title in zip(axes[0], ("Hand rules", "Learned ensemble")):
            ax.set_title(title, loc="left", fontsize=10.5, pad=7)
        save_web(fig, f"map_{pid}.png")


def build_web() -> None:
    data = D.load()
    town_maps_web(data)
    demo_map_web(data)


if __name__ == "__main__":
    build_web()
