from __future__ import annotations

import time

import numpy as np

import understory_sim as us

OPT_SEED = 7001


class SimObjective:
    def __init__(self, inst, catalog: us.SpeciesCatalog | None = None, horizon: int = 5, n_threads: int = 4,
                 opt_seed: int = OPT_SEED, m_opt: int = 128):
        self.inst = inst
        self.catalog = catalog
        self.horizon = horizon
        self.n_threads = n_threads
        self.opt_seed = opt_seed
        self.m_opt = m_opt
        self.patches = inst.sim_patches(catalog)
        self.ids = {p["id"] for p in self.patches}
        self.methods = inst.removal_methods() if hasattr(inst, "removal_methods") else {}
        self.cache: dict[tuple, dict] = {}
        self.stats = {"calls": 0, "attribution_calls": 0, "simulations": 0, "counterfactuals": 0, "seconds": 0.0}

    def run(self, removed, seed: int, n_sims: int, attribution: bool = False) -> dict:
        removed = sorted(set(removed))
        t0 = time.perf_counter()
        kw = {"catalog": self.catalog} if self.catalog is not None else {}
        if self.methods:
            kw["removal_methods"] = self.methods
        out = us.run_local_forecast(self.inst.grid, self.inst.habitat, self.patches, water=self.inst.water,
                                    horizon_years=self.horizon, n_sims=n_sims, seed=seed, removed_patch_ids=removed,
                                    attribution=attribution, n_threads=self.n_threads, **kw)
        self.stats["calls"] += 1
        self.stats["simulations"] += n_sims
        self.stats["seconds"] += time.perf_counter() - t0
        if attribution:
            self.stats["attribution_calls"] += 1
            self.stats["counterfactuals"] += n_sims * len(out["patch_prevented_m2"])
        return out

    def _record(self, removed: frozenset, seed: int, n_sims: int, out: dict) -> dict:
        rec = {
            "area": float(out["expected_invaded_m2"][-1]),
            "se": float(out["se_m2"][-1]),
            "ci90": [float(v) for v in out["ci90_m2"][-1]],
            "by_year": [float(v) for v in out["expected_invaded_m2"]],
            "by_species": {s: float(v["expected_invaded_m2"][-1]) for s, v in out["by_species"].items()},
        }
        self.cache[(removed, seed, n_sims)] = rec
        return rec

    def record(self, removed, seed: int | None = None, n_sims: int | None = None) -> dict:
        seed = self.opt_seed if seed is None else seed
        n_sims = self.m_opt if n_sims is None else n_sims
        key = (frozenset(removed), seed, n_sims)
        if key not in self.cache:
            self._record(key[0], seed, n_sims, self.run(key[0], seed, n_sims))
        return self.cache[key]

    def area(self, removed, seed: int | None = None, n_sims: int | None = None) -> float:
        return self.record(removed, seed, n_sims)["area"]

    def marginals(self, removed, seed: int | None = None, n_sims: int | None = None) -> dict[str, float]:
        seed = self.opt_seed if seed is None else seed
        n_sims = self.m_opt if n_sims is None else n_sims
        removed = frozenset(removed)
        out = self.run(removed, seed, n_sims, attribution=True)
        base = self._record(removed, seed, n_sims, out)["area"] if (removed, seed, n_sims) not in self.cache \
            else self.cache[(removed, seed, n_sims)]["area"]
        gains = {}
        for pid, prevented in out["patch_prevented_m2"].items():
            if pid.startswith("bg-"):
                continue
            gains[pid] = float(prevented[-1])
            key = (removed | {pid}, seed, n_sims)
            if key not in self.cache:
                self.cache[key] = {"area": base - gains[pid], "se": None, "ci90": None, "by_year": None,
                                   "by_species": None, "from_attribution": True}
        return gains


def score_scenarios(obj: SimObjective, sets: dict[str, list[str]], n_sims: int, seed: int,
                    parameter_draws: int = 0) -> dict[str, np.ndarray]:
    names = list(sets)
    scen = [[]] + [[(i, obj.methods[i]) if i in obj.methods else i for i in sets[n]] for n in names]
    kw = {"catalog": obj.catalog} if obj.catalog is not None else {}
    out = us.run_removal_scenarios(obj.inst.grid, obj.inst.habitat, obj.patches, scen, water=obj.inst.water,
                                   horizon_years=obj.horizon, n_sims=n_sims, seed=seed, n_threads=obj.n_threads,
                                   parameter_draws=parameter_draws, **kw)
    a = np.asarray(out["invaded_m2"])[:, :, -1]
    res = {n: a[0] - a[k + 1] for k, n in enumerate(names)}
    res["_A0"] = a[0]
    return res

