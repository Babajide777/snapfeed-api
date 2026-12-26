from app.core.exceptions import PermissionDeniedError
from app.core.logging import get_logger
from app.models.post import Post
from app.models.user import User

logger = get_logger(__name__)


def can_delete(actor: User, post: Post) -> bool:
    return post.owner_id == actor.id


def ensure_can_delete(actor: User, post: Post) -> None:
    if not can_delete(actor, post):
        logger.warning("post_delete_forbidden", post_id=str(post.id), actor_id=str(actor.id))
        raise PermissionDeniedError("You can only delete your own posts.")
