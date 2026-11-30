from __future__ import annotations

import argparse
import time

import sdm_common as C

STEPS = ("sources", "covariates", "data", "cv", "predict", "figures")


def run(step: str, refresh: bool) -> None:
    if step == "sources":
        import sdm_lidar
        import sdm_sources
        sdm_sources.records(refresh)
        sdm_sources.vector_layers(refresh)
        sdm_lidar.aggregate(refresh)
    elif step == "covariates":
        import sdm_covariates
        sdm_covariates.build()
    elif step == "data":
        import sdm_data
        sdm_data.save(sdm_data.build())
    elif step == "cv":
        from concurrent.futures import ProcessPoolExecutor
        import sdm_cv
        with ProcessPoolExecutor(len(C.SPECIES), mp_context=C.SPAWN) as pool:
            list(pool.map(sdm_cv.run_species, list(C.SPECIES)))
    elif step == "predict":
        import sdm_predict
        sdm_predict.run()
    elif step == "figures":
        import sdm_figures
        sdm_figures.build_web()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="refetch iNaturalist, MassGIS and lidar")
    ap.add_argument("--from", dest="start", choices=STEPS, default=STEPS[0])
    a = ap.parse_args()
    for step in STEPS[STEPS.index(a.start):]:
        t0 = time.time()
        print(f"== {step}", flush=True)
        run(step, a.refresh)
        print(f"   ({time.time() - t0:.0f} s)", flush=True)


if __name__ == "__main__":
    main()
