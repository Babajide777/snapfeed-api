import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.post import CAPTION_MAX_LENGTH

Caption = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=CAPTION_MAX_LENGTH),
    Field(examples=["Sunset over the Pennines"]),
]


class PostCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caption: Caption


class PostRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    caption: str
    created_at: datetime
    updated_at: datetime
