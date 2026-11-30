import { callApi, demoSessionOf, errorResponse } from "@/lib/api/upstream";
import type { ForecastLayer, LocalForecastRequest, LocalForecastResponse } from "@/lib/contracts";
import { FORECAST_SEED, FORECAST_SIMULATIONS, FORECAST_YEARS } from "@/lib/forecast/settings";

const PROPERTY_ID = /^[a-z0-9][a-z0-9-]{0,80}$/;

export async function POST(request: Request) {
  const body: unknown = await request.json().catch(() => null);
  const { property_id, removed_patch_ids = [] } = (body ?? {}) as { property_id?: unknown; removed_patch_ids?: unknown };
  if (typeof property_id !== "string" || !PROPERTY_ID.test(property_id)) {
    return errorResponse(400, "invalid_request", "property_id must be a property id.");
  }
  if (!Array.isArray(removed_patch_ids) || removed_patch_ids.length > 50 || !removed_patch_ids.every((id) => typeof id === "string")) {
    return errorResponse(400, "invalid_request", "removed_patch_ids must be a list of patch ids.");
  }

  const forecastRequest: LocalForecastRequest = {
    property_id,
    horizon_years: FORECAST_YEARS,
    n_sims: FORECAST_SIMULATIONS,
    removed_patch_ids,
    seed: FORECAST_SEED,
  };
  const result = await callApi("/forecast/local", {
    method: "POST",
    body: forecastRequest,
    timeoutMs: 60_000,
    session: demoSessionOf(request),
  });
  if (!result.ok) return Response.json(result.body, { status: result.status });

  const forecast = result.body as LocalForecastResponse;
  const layers = forecast.layers.map(
    ({ year, p_invaded_png_b64, expected_invaded_m2, ci90_m2, se_m2 }): ForecastLayer => ({
      year,
      p_invaded_png_b64,
      expected_invaded_m2,
      ci90_m2,
      se_m2,
    }),
  );
  return Response.json({ ...forecast, layers });
}
