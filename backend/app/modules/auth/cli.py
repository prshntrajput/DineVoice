"""Makes a user who is already logged in, for trying things out. Real login comes later.

uv run python -m app.modules.auth.cli "Test Cafe" manager@example.com
"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta
from typing import get_args

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.tokens import hash_token, new_token
from app.modules.auth.models import LoginSession, Role, User
from app.modules.restaurants.service import find_or_add_restaurant

# No password in the world has this hash, so nobody can log in with one.
NO_PASSWORD = "!"  # noqa: S105


async def add_logged_in_user(database_url: str, restaurant: str, email: str, role: str) -> str:
    """Gives back the secret token of the login. It works for 7 days."""
    token = new_token()
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            user_id = await connection.scalar(
                insert(User)
                .values(
                    restaurant_id=await find_or_add_restaurant(connection, restaurant),
                    email=email,
                    password_hash=NO_PASSWORD,
                    role=role,
                )
                .returning(User.id)
            )
            await connection.execute(
                insert(LoginSession).values(
                    token_hash=hash_token(token),
                    user_id=user_id,
                    expires_at=datetime.now(UTC) + timedelta(days=7),
                )
            )
    finally:
        await engine.dispose()
    return token


def main() -> int:
    parser = argparse.ArgumentParser(description="Make a logged-in user for trying things out.")
    parser.add_argument("restaurant")
    parser.add_argument("email")
    parser.add_argument("--role", choices=get_args(Role), default="manager")
    args = parser.parse_args()

    database_url = get_settings().migration_database_url
    if database_url is None:
        print("Set MIGRATION_DATABASE_URL first. See .env.example", file=sys.stderr)
        return 1
    token = asyncio.run(
        add_logged_in_user(str(database_url), args.restaurant, args.email, args.role)
    )
    print(f"Login token (we save only its hash, so you see it only now):\n{token}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
