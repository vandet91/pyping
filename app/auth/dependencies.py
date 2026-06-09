from fastapi import Depends, HTTPException, status
from app.auth.users import current_active_user
from app.models.user import User, UserRole


def _role_str(role) -> str:
    """Normalize role to plain string regardless of how SQLAlchemy returns it."""
    s = role.value if hasattr(role, "value") else str(role)
    return s.replace("UserRole.", "").lower()


async def require_admin(user: User = Depends(current_active_user)) -> User:
    if _role_str(user.role) != "admin" and not user.is_superuser:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user


async def require_viewer(user: User = Depends(current_active_user)) -> User:
    return user
