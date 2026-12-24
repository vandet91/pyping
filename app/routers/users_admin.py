from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.database import get_async_session
from app.models.user import User, UserRole
from app.auth.dependencies import require_admin
from app.utils.response import ok

router = APIRouter(prefix="/users-admin", tags=["users-admin"])


@router.get("", response_model=dict)
async def list_users(
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_admin),
):
    result = await session.execute(select(User).order_by(User.email))
    users = result.scalars().all()
    return ok([
        {
            "id": str(u.id),
            "email": u.email,
            "role": u.role.value if hasattr(u.role, 'value') else str(u.role),
            "is_active": u.is_active,
            "is_superuser": u.is_superuser,
            "is_verified": u.is_verified,
            "full_name": getattr(u, "full_name", None),
        }
        for u in users
    ])


@router.put("/{user_id}/role", response_model=dict)
async def update_role(
    user_id: str,
    body: dict,
    session: AsyncSession = Depends(get_async_session),
    current=Depends(require_admin),
):
    import uuid
    u = await session.get(User, uuid.UUID(user_id))
    if not u:
        raise HTTPException(404, "User not found")
    new_role = body.get("role")
    if new_role not in ("admin", "viewer"):
        raise HTTPException(400, "Role must be 'admin' or 'viewer'")
    if u.id == current.id and new_role != "admin":
        raise HTTPException(400, "Cannot remove your own admin role")
    u.role = UserRole(new_role)
    if new_role == "admin":
        u.is_superuser = True
    else:
        u.is_superuser = False
    await session.commit()
    return ok({"id": str(u.id), "email": u.email, "role": new_role}, "Role updated")


@router.put("/{user_id}/active", response_model=dict)
async def toggle_active(
    user_id: str,
    body: dict,
    session: AsyncSession = Depends(get_async_session),
    current=Depends(require_admin),
):
    import uuid
    u = await session.get(User, uuid.UUID(user_id))
    if not u:
        raise HTTPException(404, "User not found")
    if str(u.id) == str(current.id):
        raise HTTPException(400, "Cannot deactivate yourself")
    u.is_active = body.get("is_active", True)
    await session.commit()
    return ok({"id": str(u.id), "is_active": u.is_active}, "Status updated")


@router.delete("/{user_id}", response_model=dict)
async def delete_user(
    user_id: str,
    session: AsyncSession = Depends(get_async_session),
    current=Depends(require_admin),
):
    import uuid
    u = await session.get(User, uuid.UUID(user_id))
    if not u:
        raise HTTPException(404, "User not found")
    if str(u.id) == str(current.id):
        raise HTTPException(400, "Cannot delete yourself")
    await session.delete(u)
    await session.commit()
    return ok(message="User deleted")


@router.put("/{user_id}/password", response_model=dict)
async def reset_password(
    user_id: str,
    body: dict,
    session: AsyncSession = Depends(get_async_session),
    current=Depends(require_admin),
):
    import uuid
    from fastapi_users.password import PasswordHelper
    u = await session.get(User, uuid.UUID(user_id))
    if not u:
        raise HTTPException(404, "User not found")
    new_password = body.get("password", "")
    if len(new_password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    helper = PasswordHelper()
    u.hashed_password = helper.hash(new_password)
    await session.commit()
    return ok(message="Password updated")
