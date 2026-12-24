"""Verify Clerk session tokens. Every API route depends on this; without configuration it refuses everyone."""
import os
from functools import lru_cache

import jwt
from fastapi import Header, HTTPException

LOCAL_ORIGINS = "http://localhost:3000,http://localhost:8000"


@lru_cache(maxsize=1)
def key_client(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", timeout=4)


def current_user(authorization: str = Header("")) -> str:
    """Returns the Clerk user ID. The ID never comes from the request body or path."""
    issuer = os.getenv("CLERK_ISSUER", "").rstrip("/")
    if not issuer:
        raise HTTPException(503, "Sign-in is not configured.")
    scheme, _, token = authorization.partition(" ")
    denied = HTTPException(401, "Please sign in again.")
    if scheme.lower() != "bearer" or not token:
        raise denied
    try:
        key = key_client(issuer).get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=issuer, leeway=5,
                            options={"require": ["exp", "nbf", "iss", "sub"], "verify_aud": False})
    except jwt.PyJWKClientConnectionError as e:
        raise HTTPException(503, "Sign-in is unavailable right now. Please retry.") from e
    except jwt.PyJWTError as e:
        raise denied from e
    origins = os.getenv("CLERK_AUTHORIZED_PARTIES", LOCAL_ORIGINS).split(",")
    if claims.get("azp") not in origins or claims.get("sts") == "pending":
        raise denied
    return claims["sub"]
