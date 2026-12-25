from datetime import datetime, timedelta, timezone

import jwt
import hmac
from .security import session_tag
from .observability import record, history
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Query, APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from .database import conflict_insert, lock_management
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import session
from .models import User
from .schemas import Login, Token, UserCreate, UserOut, ManagedUser, UserUpdate

router = APIRouter(prefix="/api/auth")
hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)
ISSUER = "fd001-maintenance"
ROLES = {"admin", "engineer", "operator"}


def seed(db, settings):
    existing = db.scalar(select(User.id).where(User.username == settings.username))
    if existing is None:
        db.execute(conflict_insert(db, User).values(username=settings.username, role="engineer",
                   password_hash=hasher.hash(settings.password)).on_conflict_do_nothing(
                       index_elements=["username"]))
        db.commit()


def unauthorized():
    return HTTPException(401, "Invalid credentials or expired token",
                         headers={"WWW-Authenticate": "Bearer"})


@router.post("/login", response_model=Token)
def login(body: Login, request: Request, db: Session = Depends(session)):
    limiter = request.app.state.login_limiter
    reservation = limiter.reserve(request.client.host if request.client else "local", body.username)
    user = db.scalar(select(User).where(User.username == body.username))
    digest = user.password_hash if user else request.app.state.dummy_hash
    try:
        hasher.verify(digest, body.password)
    except (VerificationError, InvalidHashError):
        raise unauthorized()
    if user is None or not user.active or user.role not in ROLES:
        raise unauthorized()
    limiter.success(reservation)
    request.state.actor_id = user.id
    now = datetime.now(timezone.utc)
    claims = {"session":session_tag(request.app.state.secret,user), "sub": str(user.id), "iss": ISSUER, "iat": now,
              "exp": now + timedelta(minutes=30)}
    return Token(access_token=jwt.encode(claims, request.app.state.secret, algorithm="HS256"))


def current_user(request: Request, credentials: HTTPAuthorizationCredentials = Depends(bearer),
                 db: Session = Depends(session)):
    if not credentials or len(credentials.credentials)>4096:
        raise unauthorized()
    try:
        claims = jwt.decode(credentials.credentials, request.app.state.secret,
                            algorithms=["HS256"], issuer=ISSUER,
                            options={"require": ["sub", "exp", "iat", "iss"]})
        user = db.get(User, int(claims["sub"]))
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        raise unauthorized()
    if user is None or not user.active or user.role not in ROLES:
        raise unauthorized()
    tag = claims.get("session")
    if not isinstance(tag,str) or not tag.isascii() or not hmac.compare_digest(tag, session_tag(request.app.state.secret,user)):
        raise unauthorized()
    request.state.actor_id = user.id
    return user


def engineer(user: User = Depends(current_user)):
    """Maintenance actions require engineer or administrator privileges."""
    if user.role not in {"engineer", "admin"}:
        raise HTTPException(403, "Maintenance engineer or administrator required")
    return user


def admin(user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(403, "Administrator required")
    return user


def create_user(db: Session, body: UserCreate, actor_id=None):
    user = User(username=body.username, role=body.role,
                password_hash=hasher.hash(body.password))
    db.add(user)
    try:
        db.flush()
        if actor_id is not None or body.role == "admin":
            record(db, actor_id, "user.create."+body.role, user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Username already registered")
    db.refresh(user)
    return user


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.post("/users", response_model=UserOut, status_code=201,
             dependencies=[Depends(admin)])
def register_user(body: UserCreate, db: Session = Depends(session), actor: User = Depends(admin)):
    return create_user(db, body, actor.id)


@router.get("/users", response_model=list[ManagedUser], dependencies=[Depends(admin)])
def list_users(db: Session = Depends(session)):
    return db.scalars(select(User).order_by(User.id)).all()


@router.patch("/users/{user_id}", response_model=ManagedUser)
def update_user(user_id: int, body: UserUpdate, actor: User = Depends(admin),
                db: Session = Depends(session)):
    changes = body.model_dump(exclude_unset=True)
    if not changes or None in changes.values():
        raise HTTPException(422, "Supply a role or account status")
    lock_management(db, "users")
    db.refresh(actor)
    if not actor.active or actor.role != "admin":
        raise HTTPException(403, "Administrator required")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    if actor.id == user.id and (changes.get("role", "admin") != "admin" or not changes.get("active", True)):
        raise HTTPException(409, "Another administrator must change your access")
    for field, value in changes.items():
        setattr(user, field, value)
    record(db, actor.id, f"user.access.{user.role}.{'enabled' if user.active else 'disabled'}", user.id)
    db.commit()
    return user


@router.get("/audit", dependencies=[Depends(admin)])
def audit_history(before: int | None = Query(None, ge=1), limit: int = Query(50, ge=1, le=200),
                  db: Session = Depends(session)):
    return history(db, before, limit)
