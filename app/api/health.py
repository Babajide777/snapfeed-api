"""Unversioned operational endpoints for load balancers and orchestrators.

- /health: liveness, so the process is up. Never touches dependencies.
- /ready:  readiness, so dependencies (the database) are reachable.
"""

from fastapi import APIRouter, Request, Response, status

from app.api.deps import SettingsDep
from app.db.session import ping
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
    request: Request,
    response: Response,
    settings: SettingsDep,
) -> ReadinessResponse:
    checks = {"database": await ping(request.app.state.engine)}
    is_ready = all(checks.values())
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        version=settings.app_version,
        environment=settings.environment,
        checks={name: "ok" if ok else "fail" for name, ok in checks.items()},
    )
