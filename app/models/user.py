from fastapi_users.db import SQLAlchemyBaseUserTableUUID
from sqlalchemy import String, Enum
from sqlalchemy.orm import Mapped, mapped_column
import enum
from app.database import Base


class UserRole(str, enum.Enum):
    admin = "admin"
    viewer = "viewer"


class User(SQLAlchemyBaseUserTableUUID, Base):
    __tablename__ = "users"

    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.viewer)
    full_name: Mapped[str | None] = mapped_column(String(255))
