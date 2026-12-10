import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.models.audit import AccessAuditLog
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.auth import (
    AuditLogItem,
    AuthTokenResponse,
    RefreshTokenRequest,
    UserLoginRequest,
    UserProfile,
    UserRegisterRequest,
    UserUpdateRequest,
)
from app.services.audit import log_audit

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    email_norm = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == email_norm))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=email_norm,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        birth_date=payload.birth_date,
        sex_at_birth=payload.sex_at_birth,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_audit(
        db,
        user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        request=request,
    )

    return AuthTokenResponse(
        access_token=create_access_token(user.id, user.email),
        refresh_token=create_refresh_token(user.id),
        user=UserProfile.model_validate(user),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: UserLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    email_norm = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email_norm))
    if not user or not verify_password(payload.password, user.password_hash):
        log_audit(
            db,
            user_id=user.id if user else None,
            action="auth.login_failed",
            resource_type="user",
            resource_id=email_norm,
            request=request,
            status="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )

    log_audit(
        db,
        user_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        request=request,
    )

    return AuthTokenResponse(
        access_token=create_access_token(user.id, user.email),
        refresh_token=create_refresh_token(user.id),
        user=UserProfile.model_validate(user),
    )


@router.post("/refresh", response_model=AuthTokenResponse)
def refresh_tokens(
    payload: RefreshTokenRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    try:
        claims = decode_token(payload.refresh_token, expected_type="refresh")
        user_id = uuid.UUID(claims["sub"])
    except (ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        ) from exc

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )

    return AuthTokenResponse(
        access_token=create_access_token(user.id, user.email),
        refresh_token=create_refresh_token(user.id),
        user=UserProfile.model_validate(user),
    )


@router.get("/me", response_model=UserProfile)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfile:
    return UserProfile.model_validate(current_user)


@router.patch("/me", response_model=UserProfile)
def update_me(
    payload: UserUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfile:
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.birth_date is not None:
        current_user.birth_date = payload.birth_date
    if payload.sex_at_birth is not None:
        current_user.sex_at_birth = payload.sex_at_birth

    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    log_audit(
        db,
        user_id=current_user.id,
        action="auth.profile_update",
        resource_type="user",
        resource_id=str(current_user.id),
        request=request,
    )
    return UserProfile.model_validate(current_user)


@router.get("/audit-logs", response_model=list[AuditLogItem])
def list_audit_logs(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditLogItem]:
    capped = max(1, min(limit, 200))
    rows = db.scalars(
        select(AccessAuditLog)
        .where(AccessAuditLog.user_id == current_user.id)
        .order_by(desc(AccessAuditLog.created_at))
        .limit(capped)
    ).all()
    return [AuditLogItem.model_validate(r) for r in rows]
