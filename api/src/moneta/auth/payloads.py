"""HTTP bodies for sign-in. They stay in the API package."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

Locale = Literal["pt-PT", "en"]


class LoginBody(BaseModel):
    """A sign-in attempt."""

    username: Annotated[str, Field(min_length=1, max_length=64)]
    password: Annotated[str, Field(min_length=1, max_length=200)]


class PasswordBody(BaseModel):
    """A password change. The new password must differ from the current one."""

    current_password: Annotated[str, Field(min_length=1, max_length=200)]
    new_password: Annotated[str, Field(min_length=12, max_length=200)]


class LocaleBody(BaseModel):
    """The only profile field a user may change."""

    locale: Locale


class UserView(BaseModel):
    """The signed-in user, without a password hash."""

    id: str
    username: str
    display_name: str
    locale: str
