"""
Set a new password for a PyPing account when you can't log in:
  .venv\\Scripts\\python reset_password.py you@example.com

Run it without an email to list the accounts. The server can stay running.
"""
import asyncio
import getpass
import os
import sys

os.chdir(os.path.dirname(os.path.abspath(__file__)))  # .env and pyping.db are relative to the project

from fastapi_users.password import PasswordHelper
from sqlalchemy import func, select

import app.models  # noqa: F401  (registers every table)
from app.database import async_session_maker, engine
from app.models.user import User

MIN_LENGTH = 8


def ask_password() -> str:
    while True:
        password = getpass.getpass("New password (hidden while you type): ")
        if len(password) < MIN_LENGTH:
            print(f"Use at least {MIN_LENGTH} characters.")
        elif password != getpass.getpass("Repeat it: "):
            print("The two passwords don't match. Try again.")
        else:
            return password


async def main(email: str | None) -> int:
    try:
        async with async_session_maker() as session:
            if email:
                result = await session.execute(select(User).where(func.lower(User.email) == email.lower()))
                user = result.scalar_one_or_none()
                if user:
                    user.hashed_password = PasswordHelper().hash(ask_password())
                    user.is_active = True
                    await session.commit()
                    print(f"Password changed. Log in as {user.email}")
                    return 0
                print(f"No account with the email {email}.")
            print("Accounts:")
            for u in (await session.execute(select(User).order_by(User.email))).scalars():
                print(f"  {u.email}  ({u.role.value}{'' if u.is_active else ', deactivated'})")
            return 1 if email else 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else None)))
