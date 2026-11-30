from __future__ import annotations

import sys
import time

from sqlmodel import Session, col, select

from understory_api.contracts import LocalForecastRequest, utc_today
from understory_api.db import PatchRow, make_engine
from understory_api.forecast import ForecastService
from understory_api.habitat import HabitatStore
from understory_api.repository import patch_from_row
from understory_api.settings import Settings
from understory_api.simulation import Simulator
from understory_api.task_policy import TaskPolicy

YEARS, SIMULATIONS, SEED = [1, 2, 3, 4, 5], 200, 2026


def main(property_ids: list[str]) -> None:
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    habitat = HabitatStore(settings.lexington_dir, settings.habitat_source)
    simulator = Simulator(workers=settings.sim_workers)
    forecasts = ForecastService(simulator, habitat, settings.cache_dir, TaskPolicy.load(settings.task_policy_path))
    try:
        for pid in property_ids or habitat.property_ids():
            with Session(engine) as session:
                rows = session.exec(select(PatchRow).where(col(PatchRow.property_id) == pid)).all()
            started = time.perf_counter()
            request = LocalForecastRequest(property_id=pid, horizon_years=YEARS, n_sims=SIMULATIONS, seed=SEED)
            response = forecasts.forecast(request, [patch_from_row(r) for r in rows], base_year=utc_today().year)
            print(f"{pid}: {'already cached' if response.cached else 'computed'} "
                  f"({time.perf_counter() - started:.1f} s)", file=sys.stderr)
    finally:
        simulator.close()


if __name__ == "__main__":
    main(sys.argv[1:])
