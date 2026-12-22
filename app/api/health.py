"""Unversioned operational endpoints for load balancers and orchestrators.

- /health: liveness, so the process is up. Never touches dependencies.
- /ready:  readiness, so dependencies are reachable. The database check is added in stage 3.
"""

from fastapi import APIRouter, Response, status

from app.api.deps import SettingsDep
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
async def health() -> HealthResponse:
    return HealthResponse()


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def ready(
    response: Response,
    settings: SettingsDep,
) -> ReadinessResponse:
    checks: dict[str, bool] = {}  # e.g. {"database": await db_ping()} from stage 3
    is_ready = all(checks.values())
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        version=settings.app_version,
        environment=settings.environment,
        checks={name: "ok" if ok else "fail" for name, ok in checks.items()},
    )
