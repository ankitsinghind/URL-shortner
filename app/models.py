from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)

    # Links this user to all URLs they created
    urls = relationship("URL", back_populates="owner")


class URL(Base):
    __tablename__ = "urls"

    # primary_key=True: unique ID for every row (1, 2, 3...)
    # index=True: makes searching by this column faster
    id = Column(Integer, primary_key=True, index=True)

    # nullable=False: this column cannot be empty
    original_url = Column(String, nullable=False)

    # unique=True: no two rows can share the same short_code
    short_code = Column(String, unique=True, index=True, nullable=False)

    # default=0: new links start with 0 clicks automatically
    clicks = Column(Integer, default=0)

    # lambda ensures the current UTC time is captured per row (not at server startup)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    # owner_id points to users.id (nullable=True so anonymous users can still shorten links)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    owner = relationship("User", back_populates="urls")

    # Guest links expire after 7 days; logged-in users' links have expires_at=None (never expire)
    # index=True keeps expiry cleanup queries fast as the table grows
    expires_at = Column(DateTime, index=True, nullable=True)
