"""What comes into the login API and what goes out."""

from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, EmailStr, Field, SecretStr

from app.modules.auth.models import Role

# Always small letters. So one person can't get more tries by writing the email in another way.
Email = Annotated[EmailStr, Field(max_length=254), AfterValidator(str.lower)]


def is_real_text(password: SecretStr) -> SecretStr:
    """JSON can carry half a character. Python can't turn that into bytes and raises an error."""
    password.get_secret_value().encode()
    return password


# SecretStr shows only stars when someone prints or logs it.
Password = Annotated[SecretStr, Field(max_length=200), AfterValidator(is_real_text)]
NewPassword = Annotated[Password, Field(min_length=10)]


class LoginInput(BaseModel):
    email: Email
    password: Password


class PasswordChange(BaseModel):
    old_password: Password
    new_password: NewPassword


class NewManager(BaseModel):
    email: Email
    password: NewPassword


class Manager(BaseModel):
    id: UUID
    email: str


class Me(BaseModel):
    email: str
    role: Role
    restaurant: str
