from __future__ import annotations

import time
from typing import Any

import httpx

from .errors import APIError


class PlannerError(APIError):
    def __init__(self, error: str, message: str, problems: list[str] | None = None, status: int = 502):
        super().__init__(status, error, message, problems)


class PlannerClient:
    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None):
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient()
        self._health: tuple[float, dict[str, Any]] | None = None

    async def aclose(self) -> None:
        await self._client.aclose()

    def retarget(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._health = None

    async def solve(self, request: dict[str, Any], solve_seconds: float) -> dict[str, Any]:
        timeout = httpx.Timeout(connect=3.0, read=solve_seconds + 60.0, write=10.0, pool=10.0)
        try:
            response = await self._client.post(f"{self.base_url}/solve", json=request, timeout=timeout)
        except httpx.TransportError as error:
            raise PlannerError(
                "planner_unavailable",
                f"The workday planner at {self.base_url} is not reachable ({type(error).__name__}). "
                "Start it with services/planner/run.sh (or services/api/scripts/dev.sh).",
                status=503,
            ) from error
        if response.status_code == 200:
            return response.json()
        try:
            body = response.json()
        except ValueError:
            body = {"message": response.text[:500]}
        if response.status_code == 400:
            raise PlannerError("planner_rejected", body.get("message", "invalid planner request"),
                               body.get("problems", []), status=422)
        raise PlannerError("planner_error", f"planner answered HTTP {response.status_code}: {body.get('message', '')}")

    async def health(self, max_age_s: float = 5.0) -> dict[str, Any]:
        now = time.monotonic()
        if self._health is not None and now - self._health[0] < max_age_s:
            return self._health[1]
        try:
            response = await self._client.get(f"{self.base_url}/health", timeout=1.0)
            result = response.json() if response.status_code == 200 else {"status": f"http_{response.status_code}"}
        except (httpx.HTTPError, ValueError):
            result = {"status": "unreachable"}
        result = {**result, "url": self.base_url}
        self._health = (now, result)
        return result
