from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import AuthServiceDep, require_form, require_json
from app.api.responses import error_responses
from app.schemas.auth import RefreshRequest, TokenResponse, UserCreate, UserRead
from app.services.auth import TokenPair

router = APIRouter()


def _token_response(pair: TokenPair, response: Response) -> TokenResponse:
    # Token responses must never be cached (RFC 6749, section 5.1).
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return TokenResponse(
        access_token=pair.access_token,
        expires_in=pair.access_expires_in,
        refresh_token=pair.refresh_token,
        refresh_token_expires_in=pair.refresh_expires_in,
    )


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    dependencies=[Depends(require_json)],
    responses=error_responses(status.HTTP_409_CONFLICT, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE),
)
async def register(data: UserCreate, auth: AuthServiceDep) -> UserRead:
    return UserRead.from_model(await auth.register(data))


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Log in with email and password",
    description=(
        "OAuth2 password flow (form-encoded), so Swagger's **Authorize** button works. "
        "Send the email in the `username` field."
    ),
    dependencies=[Depends(require_form)],
    responses=error_responses(status.HTTP_401_UNAUTHORIZED, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE),
)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    response: Response,
    auth: AuthServiceDep,
) -> TokenResponse:
    pair = await auth.login(form.username, form.password)
    return _token_response(pair, response)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Exchange a refresh token for a new token pair",
    description="The presented refresh token is revoked; always store the new one.",
    dependencies=[Depends(require_json)],
    responses=error_responses(status.HTTP_401_UNAUTHORIZED, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE),
)
async def refresh(data: RefreshRequest, response: Response, auth: AuthServiceDep) -> TokenResponse:
    return _token_response(await auth.refresh(data.refresh_token), response)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="End the session a refresh token belongs to",
    dependencies=[Depends(require_json)],
    responses=error_responses(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE),
)
async def logout(data: RefreshRequest, auth: AuthServiceDep) -> None:
    await auth.logout(data.refresh_token)
