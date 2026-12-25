"""Signing in with a personal token.

Users come from CASHTRACE_USERS, written as "name:token,name:token". There is no
default, so nothing is open until someone chooses tokens. The token travels in a
header that another website cannot send for you, which also stops request forgery.
"""

import hmac
import os
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


def configured_users() -> dict[str, str]:
    """Token to user name."""
    users = {}
    for entry in os.getenv("CASHTRACE_USERS", "").split(","):
        name, _, token = entry.strip().partition(":")
        if name and token:
            users[token] = name
    return users


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials:
        for token, name in configured_users().items():
            # compare_digest takes the same time however much of the token matches.
            if hmac.compare_digest(credentials.credentials.encode(), token.encode()):
                return name
    raise HTTPException(401, "sign in first", headers={"WWW-Authenticate": "Bearer"})


User = Annotated[str, Depends(current_user)]
