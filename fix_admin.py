"""
Run this once to fix admin permissions:
  python fix_admin.py
"""
import asyncio
from sqlalchemy import select, update, text
from app.database import async_session_maker, create_db_and_tables
from app.models.user import User


async def main():
    await create_db_and_tables()
    async with async_session_maker() as session:
        result = await session.execute(select(User).order_by(User.email))
        users = result.scalars().all()

        if not users:
            print("No users found in database.")
            return

        print("\nCurrent users:")
        for u in users:
            print(f"  [{u.email}]  role={u.role!r}  is_superuser={u.is_superuser}  is_active={u.is_active}")

        print("\nPromoting ALL users with role='admin' to also have is_superuser=True ...")
        # Fix via raw SQL to avoid any enum issues
        await session.execute(
            text("UPDATE users SET is_superuser = 1 WHERE role IN ('admin', 'UserRole.admin')")
        )
        # Also normalise any 'UserRole.admin' string to 'admin'
        await session.execute(
            text("UPDATE users SET role = 'admin' WHERE role = 'UserRole.admin'")
        )
        await session.execute(
            text("UPDATE users SET role = 'viewer' WHERE role = 'UserRole.viewer'")
        )
        await session.commit()

        result = await session.execute(select(User).order_by(User.email))
        users = result.scalars().all()
        print("\nAfter fix:")
        for u in users:
            print(f"  [{u.email}]  role={u.role!r}  is_superuser={u.is_superuser}  is_active={u.is_active}")

        print("\nDone. Restart the server.")


asyncio.run(main())
