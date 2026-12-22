from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .database import session
from .models import User
from .schemas import Login, Token

router = APIRouter(prefix="/api/auth")
hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)
ISSUER = "fd001-maintenance"


def seed(db, settings):
    existing = db.scalar(select(User.id).where(User.username == settings.username))
    if existing is None:
        db.execute(insert(User).values(username=settings.username, role="engineer",
                   password_hash=hasher.hash(settings.password)).on_conflict_do_nothing(
                       index_elements=["username"]))
        db.commit()


def unauthorized():
    return HTTPException(401, "Invalid credentials or expired token",
                         headers={"WWW-Authenticate": "Bearer"})


@router.post("/login", response_model=Token)
def login(body: Login, request: Request, db: Session = Depends(session)):
    user = db.scalar(select(User).where(User.username == body.username))
    digest = user.password_hash if user else request.app.state.dummy_hash
    try:
        hasher.verify(digest, body.password)
    except VerifyMismatchError:
        raise unauthorized()
    if user is None:
        raise unauthorized()
    now = datetime.now(timezone.utc)
    claims = {"sub": str(user.id), "iss": ISSUER, "iat": now,
              "exp": now + timedelta(minutes=30)}
    return Token(access_token=jwt.encode(claims, request.app.state.secret, algorithm="HS256"))


def engineer(request: Request, credentials: HTTPAuthorizationCredentials = Depends(bearer),
             db: Session = Depends(session)):
    if not credentials:
        raise unauthorized()
    try:
        claims = jwt.decode(credentials.credentials, request.app.state.secret,
                            algorithms=["HS256"], issuer=ISSUER,
                            options={"require": ["sub", "exp", "iat", "iss"]})
        user = db.get(User, int(claims["sub"]))
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        raise unauthorized()
    if user is None or user.role != "engineer":
        raise unauthorized()
    return user
