from fastapi import APIRouter, status

from app.api.deps import CurrentUserDep
from app.api.responses import error_responses
from app.schemas.auth import UserRead

router = APIRouter()


@router.get(
    "/me",
    response_model=UserRead,
    summary="The authenticated user",
    responses=error_responses(status.HTTP_401_UNAUTHORIZED),
)
async def me(user: CurrentUserDep) -> UserRead:
    return UserRead.from_model(user)
