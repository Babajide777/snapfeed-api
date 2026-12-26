import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status

from app.api.deps import CurrentUserDep, PostServiceDep, require_multipart
from app.api.responses import error_responses
from app.schemas.pagination import CursorPage
from app.schemas.post import PostCreate, PostRead
from app.services.media import ALLOWED_MIME_TYPES

router = APIRouter()

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


@router.post(
    "",
    response_model=PostRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a post with an image or video",
    description=(
        "Multipart upload. Accepted types (detected from the file's bytes, not its name): "
        + ", ".join(ALLOWED_MIME_TYPES)
        + "."
    ),
    dependencies=[Depends(require_multipart)],
    responses=error_responses(
        status.HTTP_400_BAD_REQUEST,
        status.HTTP_401_UNAUTHORIZED,
        status.HTTP_413_CONTENT_TOO_LARGE,
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        status.HTTP_502_BAD_GATEWAY,
        status.HTTP_503_SERVICE_UNAVAILABLE,
    ),
)
async def create_post(
    file: Annotated[UploadFile, File(description="The image or video.")],
    data: Annotated[PostCreate, Form()],
    request: Request,
    response: Response,
    user: CurrentUserDep,
    service: PostServiceDep,
) -> PostRead:
    post = await service.create_post(
        data, owner=user, file=file.file, filename=file.filename or "upload"
    )
    response.headers["Location"] = str(request.url_for("get_post", post_id=post.id))
    return PostRead.from_model(post)


@router.get(
    "",
    response_model=CursorPage[PostRead],
    summary="List posts, newest first",
    responses=error_responses(status.HTTP_400_BAD_REQUEST),
)
async def list_posts(
    service: PostServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[
        str | None, Query(max_length=256, description="`next_cursor` from the previous page.")
    ] = None,
) -> CursorPage[PostRead]:
    page = await service.list_posts(limit=limit, cursor=cursor)
    return CursorPage[PostRead](
        items=[PostRead.from_model(post) for post in page.items],
        next_cursor=page.next_cursor,
    )


@router.get(
    "/{post_id}",
    response_model=PostRead,
    summary="Get a post",
    responses=error_responses(status.HTTP_404_NOT_FOUND),
)
async def get_post(post_id: uuid.UUID, service: PostServiceDep) -> PostRead:
    return PostRead.from_model(await service.get_post(post_id))


@router.delete(
    "/{post_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete one of your posts and its media",
    responses=error_responses(
        status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND
    ),
)
async def delete_post(post_id: uuid.UUID, user: CurrentUserDep, service: PostServiceDep) -> None:
    await service.delete_post(post_id, actor=user)
