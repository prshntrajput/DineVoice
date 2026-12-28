"""Makes a user who can log in. We use it for the first owner of a restaurant.

uv run python -m app.modules.auth.cli "Test Cafe" owner@example.com
"""

import argparse
import asyncio
import secrets
import sys
from typing import get_args

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.modules.auth.models import Role, User
from app.modules.auth.passwords import Passwords
from app.modules.auth.schemas import Email
from app.modules.restaurants.service import find_or_add_restaurant


async def add_user(database_url: str, restaurant: str, email: str, role: str) -> str:
    """Gives back the new password. We save only its hash, so nobody can read it again."""
    password = secrets.token_urlsafe(12)
    password_hash = await Passwords().hash(password)
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                insert(User).values(
                    restaurant_id=await find_or_add_restaurant(connection, restaurant),
                    email=TypeAdapter[str](Email).validate_python(email),
                    password_hash=password_hash,
                    role=role,
                )
            )
    finally:
        await engine.dispose()
    return password


def main() -> int:
    parser = argparse.ArgumentParser(description="Make a user who can log in.")
    parser.add_argument("restaurant")
    parser.add_argument("email")
    parser.add_argument("--role", choices=get_args(Role), default="owner")
    args = parser.parse_args()

    database_url = get_settings().migration_database_url
    if database_url is None:
        print("Set MIGRATION_DATABASE_URL first. See .env.example", file=sys.stderr)
        return 1
    try:
        password = asyncio.run(add_user(str(database_url), args.restaurant, args.email, args.role))
    except ValidationError:
        print("This is not an email address.", file=sys.stderr)
        return 1
    except IntegrityError:
        print("A user with this email exists already.", file=sys.stderr)
        return 1
    print(f"Password (you see it only now):\n{password}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
