import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import COOKIE_NAME, get_current_user
from app.database import get_db
from app.models.user import User
from app.rate_limit import RateLimiter, client_ip
from app.schemas.job import JobPreferences
from app.schemas.user import (
    ForgotPasswordRequest,
    ResetPasswordRequest,
    SessionRead,
    UserCreate,
    UserLogin,
    UserRead,
)
from app.services import demo_service, email_service
from app.services.auth_service import (
    JWT_EXPIRE_MINUTES,
    authenticate_user,
    create_access_token,
    create_password_reset_token,
    get_user_by_email,
    get_user_by_reset_token,
    register_user,
)
from app.services.auth_service import (
    reset_password as reset_password_service,
)

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_MAX_AGE = JWT_EXPIRE_MINUTES * 60
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")

# Local dev: frontend/backend are different ports on the same "localhost" site,
# so Lax + non-Secure works over plain HTTP. Once deployed, frontend and backend
# live on different domains entirely (e.g. vercel.app vs onrender.com) — that's
# cross-site, so the cookie needs SameSite=None + Secure (HTTPS-only) or browsers
# will silently drop it on cross-origin requests. Toggle with ENV=production.
IS_PRODUCTION = os.getenv("ENV", "development") == "production"
COOKIE_SAMESITE: Literal["lax", "none"] = "none" if IS_PRODUCTION else "lax"
COOKIE_SECURE = IS_PRODUCTION


# Rate limits for the unauthenticated endpoints. Generous enough that a
# person mistyping a password never notices, tight enough to blunt
# credential stuffing, account-creation spam, and reset-email bombing.
# In-process only (single Render instance); see app/rate_limit.py.
register_limiter = RateLimiter(limit=10, window_seconds=3600)  # per IP
login_limiter = RateLimiter(limit=20, window_seconds=900)  # per IP + email
forgot_password_limiter = RateLimiter(limit=5, window_seconds=3600)  # per email
forgot_password_ip_limiter = RateLimiter(limit=20, window_seconds=3600)  # per IP
reset_password_limiter = RateLimiter(limit=10, window_seconds=3600)  # per IP

# bcrypt rejects passwords over 72 bytes (and silently truncating would make
# distinct passwords collide), so reject them up front with a clear message
# instead of letting hashing raise a 500. Checking character length first
# avoids encoding an arbitrarily large string just to measure it.
MAX_PASSWORD_BYTES = 72


def _password_too_long(value: str) -> bool:
    return len(value) > MAX_PASSWORD_BYTES or len(value.encode("utf-8")) > MAX_PASSWORD_BYTES


def _set_session_cookie(response: Response, user_id: int) -> str:
    """Sets the session cookie and returns the token, so credential
    endpoints can also hand it to the client as a Bearer fallback for
    browsers that block cross-site cookies (see schemas.SessionRead)."""
    token = create_access_token(user_id)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite=COOKIE_SAMESITE,
        secure=COOKIE_SECURE,
    )
    return token


def _session_read(user: User, token: str) -> SessionRead:
    return SessionRead(**UserRead.model_validate(user).model_dump(), session_token=token)


@router.post("/register", response_model=SessionRead, status_code=201)
def register(data: UserCreate, request: Request, response: Response, db: Session = Depends(get_db)):
    register_limiter.check(client_ip(request))
    if _password_too_long(data.password):
        raise HTTPException(
            status_code=422,
            detail="Password must be at most 72 characters. Please choose a shorter one.",
        )
    if get_user_by_email(db, data.email) is not None:
        raise HTTPException(status_code=400, detail="Email already registered")
    user = register_user(db, data)
    token = _set_session_cookie(response, user.id)
    return _session_read(user, token)


# Each demo seeds a few dozen rows, so keep one visitor from creating hundreds.
demo_limiter = RateLimiter(limit=5, window_seconds=3600)


@router.post("/demo", response_model=SessionRead, status_code=201)
def start_demo(request: Request, response: Response, db: Session = Depends(get_db)):
    demo_limiter.check(client_ip(request))
    demo_service.purge_expired_demos(db)
    user = demo_service.create_demo_user(db)
    token = _set_session_cookie(response, user.id)
    return _session_read(user, token)


@router.post("/login", response_model=SessionRead)
def login(data: UserLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    login_limiter.check(f"{client_ip(request)}:{data.email.lower()}")
    # An over-long password can never match a stored hash; fail with the
    # same generic 401 as any bad login rather than crashing in bcrypt.
    if _password_too_long(data.password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    user = authenticate_user(db, data.email, data.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = _set_session_cookie(response, user.id)
    return _session_read(user, token)


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, samesite=COOKIE_SAMESITE, secure=COOKIE_SECURE)


@router.get("/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me/preferences", response_model=UserRead)
def update_preferences(
    data: JobPreferences,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if data.job_keywords is not None:
        cleaned = {k.strip()[:60] for k in data.job_keywords if k.strip()}
        current_user.job_keywords = sorted(cleaned, key=str.lower)
    if data.digest_enabled is not None:
        current_user.digest_enabled = data.digest_enabled
    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/forgot-password", status_code=204)
def forgot_password(data: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    # Per-email cap stops reset-email bombing one victim from rotating IPs;
    # per-IP cap stops one sender spraying many addresses.
    forgot_password_ip_limiter.check(client_ip(request))
    forgot_password_limiter.check(data.email.lower())
    # Always returns 204 regardless of whether the email exists — revealing
    # that would let anyone enumerate registered accounts.
    user = get_user_by_email(db, data.email)
    if user is not None:
        token = create_password_reset_token(db, user)
        reset_url = f"{FRONTEND_URL}/reset-password?token={token}"
        email_service.send_password_reset_email(user.email, reset_url)


@router.post("/reset-password", status_code=204)
def reset_password(data: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    reset_password_limiter.check(client_ip(request))
    if _password_too_long(data.new_password):
        raise HTTPException(
            status_code=422,
            detail="Password must be at most 72 characters. Please choose a shorter one.",
        )
    user = get_user_by_reset_token(db, data.token)
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link")
    reset_password_service(db, user, data.new_password)
