import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter, NullFormatter
from scipy.optimize import brentq
from scipy.special import gammaincc, gammaln

import understory_sim as us

REPO = Path(__file__).resolve().parents[2]
FONTS = REPO / "data" / "processed" / "regional" / "sources" / "fonts"
PAPER, INK, MUTED, FOG = "#F4F1EA", "#1B1D1A", "#6B6A66", "#E3DFD4"
SPECIES = {
    "oriental_bittersweet": ("Oriental bittersweet (birds)", "seed", "#E8762B"),
    "burning_bush": ("Burning bush (birds)", "seed", "#C8102E"),
    "knotweed": ("Knotweed (rhizome)", "rhizome", "#8BAF3C"),
    "tree_of_heaven": ("Tree of heaven (wind)", "seed", "#A35E1F"),
}


def component_tail(c: dict, r: np.ndarray) -> np.ndarray:
    family = c["family"]
    b = c["shape"]["value"] if "shape" in c else 1.0
    if "mean_distance_m" in c:
        m = c["mean_distance_m"]["value"]
        scale = ((2 * m * np.exp(gammaln(b) - gammaln(b - 0.5)) / np.sqrt(np.pi)) ** 2 if family == "2dt"
                 else m * np.exp(gammaln(2 / b) - gammaln(3 / b)))
    else:
        med = c["median_distance_m"]["value"]
        scale = (med**2 / (2 ** (1 / b) - 1) if family == "2dt"
                 else med / brentq(lambda t: gammaincc(2 / b, t) - 0.5, 1e-12, 1e3) ** (1 / b))
    return (1 + r * r / scale) ** (-b) if family == "2dt" else gammaincc(2 / b, (r / scale) ** b)


def kernel_tail(kernel: dict, r: np.ndarray) -> np.ndarray:
    components = kernel["components"]
    weights = [c["weight"]["value"] if "weight" in c else 1.0 for c in components]
    tail = sum(w * component_tail(c, r) for w, c in zip(weights, components))
    if "max_distance_m" in kernel:
        cut = kernel["max_distance_m"]["value"]
        at_cut = sum(w * component_tail(c, np.array([cut]))[0] for w, c in zip(weights, components))
        tail = np.where(r < cut, (tail - at_cut) / (1 - at_cut), np.nan)
    return tail


def kernel_curves():
    params = json.loads(us.default_species_params_json())
    r = np.logspace(0, np.log10(3000), 500)
    for key, (label, channel, colour) in SPECIES.items():
        spec = next(c for c in params["species"][key]["dispersal"] if c["channel"] == channel)
        yield label, colour, r, kernel_tail(spec["kernel"], r)


def site_font() -> str:
    files = sorted(FONTS.glob("Inter-*.ttf"))
    for path in files:
        font_manager.fontManager.addfont(str(path))
    return "Inter" if files else "DejaVu Sans"


def kernels(out: str) -> None:
    plt.rcParams.update({"font.family": site_font(), "font.size": 9.5, "text.color": INK, "axes.labelcolor": MUTED,
                         "axes.edgecolor": "#CFCABD", "xtick.color": MUTED, "ytick.color": MUTED,
                         "xtick.minor.size": 0, "ytick.minor.size": 0})
    fig, ax = plt.subplots(figsize=(7.2, 3.8), facecolor=PAPER)
    for label, colour, r, tail in kernel_curves():
        ax.plot(r, tail, color=colour, lw=2.4, solid_capstyle="round", label=label)
    ax.set(xscale="log", yscale="log", xlim=(1, 3000), ylim=(1e-4, 1.25), facecolor=PAPER,
           xlabel="Distance (m)", ylabel="Share carried farther")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v * 100:.4g}%"))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_minor_formatter(NullFormatter())
    ax.grid(True, which="major", color=FOG, lw=0.8)
    ax.tick_params(length=0, pad=6)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0.2, 0.02), handlelength=1.8, labelspacing=0.6)
    fig.tight_layout()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=250, facecolor=PAPER)
    print(f"wrote {out}")


if __name__ == "__main__":
    kernels(sys.argv[1] if len(sys.argv) > 1 else str(REPO / "research" / "simulator" / "figures" / "dispersal_kernels.png"))
