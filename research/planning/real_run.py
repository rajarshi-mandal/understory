from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import OUT

import numpy as np

from common import PROPERTY_LABELS, sim_fingerprint, write_json
from compare import run_real
from instance import REAL_CREWS
from scenarios import load_patch_map

REAL = OUT / "real"
PROPS = ["turning-mill-pond", "wright-farm"]


def fetch(source: str) -> Path:
    with urllib.request.urlopen(source, timeout=30) as r:
        doc = json.loads(r.read().decode())
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%MZ")
    REAL.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, indent=None)
    (REAL / f"patches-{stamp}.geojson").write_text(text)
    (REAL / "patches-latest.geojson").write_text(text)
    return REAL / "patches-latest.geojson"


def describe(path: Path) -> dict:
    doc = json.loads(path.read_text())
    feats = doc["features"]
    by = collections.Counter((f["properties"].get("property_id"), f["properties"].get("species"),
                              "forecast" if f["properties"].get("forecast", True) is not False else "not simulated")
                             for f in feats)
    labels = collections.Counter((f["properties"].get("decision") or {}).get("label_source", "unrecorded")
                                 for f in feats)
    return {"n_patches": len(feats), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()[:16],
            "by_property_species": {f"{k[0]}|{k[1]}|{k[2]}": v for k, v in sorted(by.items(), key=str)},
            "label_sources": dict(labels),
            "area_known": sum(1 for f in feats if f["properties"].get("area_m2") is not None)}


def label_text(path: Path) -> tuple[str, list[str]]:
    feats = json.loads(path.read_text())["features"]
    sim = [f["properties"] for f in feats if f["properties"].get("forecast", True) is not False]
    sources = collections.Counter((f["properties"].get("decision") or {}).get("label_source", "unrecorded")
                                  for f in feats)

    def fmt(days: set) -> str:
        by_month: dict[str, list[int]] = {}
        for d in sorted(days):
            by_month.setdefault(d.strftime("%b"), []).append(d.day)
        parts = [" and ".join(str(x) for x in v) + f" {m}" if len(v) <= 2 else ", ".join(str(x) for x in v[:-1])
                 + f" and {v[-1]} {m}" for m, v in by_month.items()]
        return " and ".join(parts)

    def when(patches: list[dict]) -> str:
        dates: dict[str, set] = {}
        for p in patches:
            if p.get("observed_at"):
                dates.setdefault(p.get("property_id"), set()).add(dt.date.fromisoformat(p["observed_at"][:10]))
        return "; ".join(f"{PROPERTY_LABELS.get(k, k)} {fmt(v)}" for k, v in sorted(dates.items(), key=lambda kv: str(kv[0])))

    if sources.get("steward_confirmed"):
        label = (f"real field patches: PROVISIONAL, steward-confirmed model suggestions pending a blind relabel "
                 f"({when(sim)})")
        caveats = ["species labels are steward-confirmed model suggestions, provisional until a blind relabel"]
    else:
        blind = [p for p in sim if (p.get("decision") or {}).get("label_source") == "blind"]
        rest = [p for p in sim if (p.get("decision") or {}).get("label_source") != "blind"]
        label = f"real field patches, blind-labelled by the steward ({when(blind or sim)})"
        caveats = [f"label sources: {dict(sources)}"]
        if blind and rest:
            caveats.append(f"{len(rest)} simulated patches predate the blind check ({when(rest)}); "
                           "their label source is unrecorded")
    caveats += ["no patch sizes recorded: every patch is the 25 m² default disc"
                if not any(p.get("area_m2") for p in sim) else "some patch sizes recorded",
                "bittersweet height/fruiting unrecorded: the task policy pulls it (a cut would roughly halve its value)"]
    return label, caveats


def summarize(run: dict) -> dict:
    out = {}
    for crew, c in run["crews"].items():
        ms = c["methods"]
        Ff = np.array(ms["steward"]["F_eval_sims"])
        rows = {}
        for m, r in ms.items():
            F = np.array(r["F_eval_sims"])
            rows[m] = {
                "n": r["n"],
                "prevented_m2": float(F.mean()),
                "vs_steward": {"rel": float(F.mean() / max(Ff.mean(), 1e-9) - 1)},
            }
        out[crew] = {"crew": c["crew"], "A0_m2": float(np.mean(c["A0_eval_sims"])),
                     "steward_order": c["detail"]["steward"]["order"],
                     "groups": c["detail"]["groups"]["members"],
                     "methods": rows}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="http://localhost:8000/patches", help="Patch GeoJSON URL or file")
    ap.add_argument("--threads", type=int, default=4)
    args = ap.parse_args()
    path = fetch(args.source) if args.source.startswith("http") else Path(args.source)
    data = describe(path)
    print(f"{data['n_patches']} patches ({data['sha256']}); labels {data['label_sources']}", flush=True)
    label, caveats = label_text(path)
    results = {"label": label, "source": args.source, "snapshot": data,
               "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "sim_build": sim_fingerprint(), "habitat_source": "best", "crews": REAL_CREWS,
               "caveats": caveats, "properties": {}}
    for pid in PROPS:
        fc = load_patch_map(path, pid, impute="default")
        fc["metadata"]["label"] = label
        n = sum(1 for f in fc["features"] if f["properties"]["removable"])
        if n == 0:
            print(f"{pid}: no simulated candidate patches", flush=True)
            continue
        sid = fc["metadata"]["scenario_id"]
        run = run_real(fc, n_threads=args.threads, out_path=REAL / f"{sid}.json")
        for spot in run["instance"].get("spots") or []:
            results["caveats"].append(f"{PROPERTY_LABELS.get(pid, pid)}: {' and '.join(spot)} are on one spot (they "
                                      "share most of their simulator cells), planned and valued as one job")
        results["properties"][pid] = {"scenario_id": sid, "candidates": run["instance"]["candidates"],
                                      "candidates_by_species": run["instance"]["candidates_by_species"],
                                      "A0_opt_m2": run["A0_opt_m2"], "summary": summarize(run)}
        write_json(results, REAL / "results_real.json")
    print(f"wrote {REAL / 'results_real.json'}", flush=True)


if __name__ == "__main__":
    main()
