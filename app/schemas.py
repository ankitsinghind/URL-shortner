from datetime import datetime

from pydantic import BaseModel, ConfigDict, HttpUrl


# Input schema: what the user sends to create a short link
class URLCreate(BaseModel):
    original_url: HttpUrl  # automatically rejects things like "hello" or "123"


# Input schema: what the user sends to update an existing short link
class URLUpdate(BaseModel):
    original_url: HttpUrl


# Output schema: what our API sends back
class URLInfo(BaseModel):
    short_code: str
    original_url: str
    clicks: int
    created_at: datetime
    expires_at: datetime | None = None

    # Tells Pydantic it can read attributes directly from a SQLAlchemy object (e.g. url.short_code)
    model_config = ConfigDict(from_attributes=True)


# Input schema: what a user sends to register
class UserCreate(BaseModel):
    username: str
    password: str


# Output schema: never return hashed_password!
class UserInfo(BaseModel):
    id: int
    username: str

    model_config = ConfigDict(from_attributes=True)
