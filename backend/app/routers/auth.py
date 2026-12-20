import hashlib
from datetime import datetime
from app.utils_time import utc_now
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Header, Request, Response, status
from sqlalchemy.orm import Session

from app.config import resolve_environment, settings
from app.database import get_db
from app.models.user import User
from app.models.business import Business, BusinessMembership, StaffInvitation, RoleEnum
from app.schemas.auth import (
    UserRegister,
    UserLogin,
    Token,
    UserOut,
    BusinessSummary,
    AuthStatus,
    SwitchBusinessRequest,
    ChangePasswordRequest,
    ChangePasswordResponse,
    InvitationPreviewOut,
    InvitationAcceptRequest,
)
from app.services.auth_service import (
    create_access_token,
    decode_access_token,
    hash_password,
    issue_refresh_token,
    revoke_all_user_refresh_tokens,
    revoke_refresh_token,
    rotate_refresh_token,
    verify_password,
)
from app.dependencies import get_current_user, oauth2_scheme, record_audit_log

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _hash_invite_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def _mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        masked_local = local[:1] + "*"
    else:
        masked_local = local[:2] + "***"
    return f"{masked_local}@{domain}" if domain else masked_local


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    is_prod = resolve_environment() in ("production", "staging")
    max_age = settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    is_prod = resolve_environment() in ("production", "staging")
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        path="/api/v1/auth",
    )


@router.post("/register", response_model=Token)
def register_owner_and_business(
    data: UserRegister,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email_lower = data.email.lower().strip()
    clean_phone = data.phone.strip() if data.phone and data.phone.strip() else None

    # 1. Check if email or phone already registered
    existing_user = db.query(User).filter(User.email == email_lower).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email address already exists"
        )
    if clean_phone:
        existing_phone = db.query(User.id).filter(User.phone == clean_phone).first()
        if existing_phone:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This phone number is already linked to an existing account"
            )

    # 2. Create User (independent registered owner -> origin_business_id stays NULL)
    new_user = User(
        email=email_lower,
        phone=clean_phone,
        full_name=data.full_name,
        hashed_password=hash_password(data.password),
        is_active=True,
        token_version=1,
        origin_business_id=None,
    )
    db.add(new_user)
    db.flush()

    # 3. Create Business Workspace
    new_business = Business(
        name=data.business_name,
        gstin=data.gstin,
        phone=clean_phone,
        email=email_lower,
        city=data.city,
        district=data.district,
        state=data.state,
        currency="INR",
        timezone="Asia/Kolkata",
        locale="kn-IN",
        is_active=True
    )
    db.add(new_business)
    db.flush()

    # 4. Associate as OWNER
    membership = BusinessMembership(
        user_id=new_user.id,
        business_id=new_business.id,
        role=RoleEnum.OWNER,
        is_active=True
    )
    db.add(membership)
    refresh_raw, _ = issue_refresh_token(
        db,
        new_user.id,
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()

    record_audit_log(
        db=db,
        business_id=new_business.id,
        user_id=new_user.id,
        action="REGISTER_BUSINESS",
        entity_type="business",
        entity_id=str(new_business.id),
        details={"business_name": new_business.name, "owner_email": new_user.email}
    )

    # 5. Issue JWT + HttpOnly refresh cookie
    token_data = {
        "sub": str(new_user.id),
        "business_id": new_business.id,
        "role": RoleEnum.OWNER.value,
        "tv": new_user.token_version,
    }
    access_token = create_access_token(token_data)
    _set_refresh_cookie(response, refresh_raw)

    return Token(
        access_token=access_token,
        token_type="bearer",
        user_id=new_user.id,
        business_id=new_business.id,
        role=RoleEnum.OWNER,
        business_name=new_business.name
    )


@router.post("/login", response_model=Token)
def login_user(
    data: UserLogin,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.email == data.email.lower().strip()).first()
    if not user or not verify_password(data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password"
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive. Contact platform support."
        )

    # Find user's active memberships in active businesses
    memberships = (
        db.query(BusinessMembership)
        .join(Business, Business.id == BusinessMembership.business_id)
        .filter(
            BusinessMembership.user_id == user.id,
            BusinessMembership.is_active == True,
            Business.is_active == True,
        )
        .order_by(BusinessMembership.id.asc())
        .all()
    )

    if not memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active shop workspace associated with this account"
        )

    # By default, open the user's primary/first active business immediately
    primary_membership = memberships[0]
    business = db.query(Business).filter(
        Business.id == primary_membership.business_id,
        Business.is_active == True,
    ).first()

    token_data = {
        "sub": str(user.id),
        "business_id": primary_membership.business_id,
        "role": primary_membership.role.value,
        "tv": user.token_version,
    }
    access_token = create_access_token(token_data)
    refresh_raw, _ = issue_refresh_token(
        db,
        user.id,
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()
    _set_refresh_cookie(response, refresh_raw)

    record_audit_log(
        db=db,
        business_id=primary_membership.business_id,
        user_id=user.id,
        action="LOGIN",
        entity_type="user",
        entity_id=str(user.id),
        details={"email": user.email}
    )

    return Token(
        access_token=access_token,
        token_type="bearer",
        user_id=user.id,
        business_id=primary_membership.business_id,
        role=primary_membership.role,
        business_name=business.name if business else "SmartStock"
    )


@router.post("/switch-business", response_model=Token)
def switch_active_business(
    req: SwitchBusinessRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    membership = (
        db.query(BusinessMembership)
        .join(Business, Business.id == BusinessMembership.business_id)
        .filter(
            BusinessMembership.user_id == current_user.id,
            BusinessMembership.business_id == req.business_id,
            BusinessMembership.is_active == True,
            Business.is_active == True,
        )
        .first()
    )

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to switch to this business workspace"
        )

    business = db.query(Business).filter(
        Business.id == req.business_id,
        Business.is_active == True,
    ).first()
    if not business:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target business workspace not found or inactive"
        )

    token_data = {
        "sub": str(current_user.id),
        "business_id": business.id,
        "role": membership.role.value,
        "tv": current_user.token_version,
    }
    access_token = create_access_token(token_data)

    return Token(
        access_token=access_token,
        token_type="bearer",
        user_id=current_user.id,
        business_id=business.id,
        role=membership.role,
        business_name=business.name
    )


@router.post("/change-password", response_model=ChangePasswordResponse)
def change_own_password(
    req: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_business_id: Optional[str] = Header(None, alias="X-Business-ID"),
):
    if not verify_password(req.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect"
        )
    if req.new_password.strip() == "smartstock123" or len(req.new_password.strip()) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 8 characters and not use default placeholders"
        )

    locked_user = db.query(User).filter(User.id == current_user.id).with_for_update().first()
    locked_user.hashed_password = hash_password(req.new_password)
    locked_user.token_version = (locked_user.token_version or 1) + 1
    revoke_all_user_refresh_tokens(db, locked_user.id)
    refresh_raw, _ = issue_refresh_token(
        db,
        locked_user.id,
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()
    db.refresh(locked_user)
    _set_refresh_cookie(response, refresh_raw)

    memberships = (
        db.query(BusinessMembership)
        .join(Business, Business.id == BusinessMembership.business_id)
        .filter(
            BusinessMembership.user_id == locked_user.id,
            BusinessMembership.is_active == True,
            Business.is_active == True,
        )
        .order_by(BusinessMembership.id.asc())
        .all()
    )
    active_m = memberships[0] if memberships else None
    if x_business_id and x_business_id.strip().isdigit():
        requested_m = next((m for m in memberships if m.business_id == int(x_business_id.strip())), None)
        if requested_m:
            active_m = requested_m

    token_payload = {
        "sub": str(locked_user.id),
        "tv": locked_user.token_version,
    }
    if active_m:
        token_payload["business_id"] = active_m.business_id
        token_payload["role"] = active_m.role.value
        record_audit_log(
            db=db,
            business_id=active_m.business_id,
            user_id=locked_user.id,
            action="CHANGE_PASSWORD",
            entity_type="user",
            entity_id=str(locked_user.id),
            details={"email": locked_user.email},
        )

    return ChangePasswordResponse(
        message="Password updated successfully. Previous sessions have been revoked.",
        access_token=create_access_token(token_payload),
        token_type="bearer",
    )


@router.get("/invitations/preview", response_model=InvitationPreviewOut)
def preview_staff_invitation(token: str, db: Session = Depends(get_db)):
    if not token or len(token.strip()) < 16:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invitation token")

    inv = (
        db.query(StaffInvitation)
        .filter(StaffInvitation.token_hash == _hash_invite_token(token))
        .first()
    )
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")

    if inv.status == "PENDING" and inv.expires_at <= utc_now():
        inv.status = "EXPIRED"
        db.commit()

    biz = db.query(Business).filter(Business.id == inv.business_id, Business.is_active == True).first()
    if not biz:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inviting store workspace is inactive")

    return InvitationPreviewOut(
        business_name=biz.name,
        role=inv.role,
        masked_email=_mask_email(inv.email),
        full_name=inv.full_name,
        status=inv.status,
        expires_at=inv.expires_at,
    )


@router.post("/invitations/accept", response_model=Token)
def accept_staff_invitation(
    req: InvitationAcceptRequest,
    request: Request,
    response: Response,
    bearer_token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    current_user: Optional[User] = None
    if bearer_token:
        payload = decode_access_token(bearer_token)
        if payload is None or payload.get("sub") is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication session")
        try:
            uid = int(payload.get("sub"))
        except (TypeError, ValueError):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication session")
        tv = payload.get("tv")
        if not isinstance(tv, int) or isinstance(tv, bool):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please log in again.")
        current_user = db.query(User).filter(User.id == uid, User.is_active == True).first()
        if not current_user or current_user.token_version != tv:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please log in again.")

    inv = (
        db.query(StaffInvitation)
        .filter(StaffInvitation.token_hash == _hash_invite_token(req.token))
        .with_for_update()
        .first()
    )
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation token is invalid")

    if inv.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invitation is already {inv.status.lower()}"
        )

    if inv.expires_at <= utc_now():
        inv.status = "EXPIRED"
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation has expired")

    if inv.role == RoleEnum.OWNER:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invitation role")

    biz = db.query(Business).filter(Business.id == inv.business_id, Business.is_active == True).first()
    if not biz:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inviting store workspace not found")

    email_lower = inv.email.lower().strip()
    existing_user = db.query(User).filter(User.email == email_lower).first()

    target_user: User
    if current_user is not None:
        if current_user.email.lower().strip() != email_lower:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This invitation was issued for a different email address"
            )
        target_user = current_user
        existing_m = (
            db.query(BusinessMembership)
            .filter(
                BusinessMembership.business_id == inv.business_id,
                BusinessMembership.user_id == target_user.id,
            )
            .first()
        )
        if existing_m and existing_m.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You are already an active member of this business"
            )
        if existing_m:
            existing_m.is_active = True
            existing_m.role = inv.role
        else:
            db.add(
                BusinessMembership(
                    business_id=inv.business_id,
                    user_id=target_user.id,
                    role=inv.role,
                    is_active=True,
                )
            )
    else:
        if existing_user is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account already exists for this email. Please sign in to accept this invitation."
            )
        if not req.password or len(req.password.strip()) < 8:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password must be at least 8 characters to create your staff account"
            )
        if req.password.strip() == "smartstock123":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Default placeholder password is not permitted"
            )

        clean_name = (req.full_name or inv.full_name or "").strip()
        if len(clean_name) < 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Full name must be at least 2 characters"
            )

        clean_phone = inv.phone.strip() if inv.phone and inv.phone.strip() else None
        if clean_phone and db.query(User.id).filter(User.phone == clean_phone).first():
            clean_phone = None

        target_user = User(
            email=email_lower,
            full_name=clean_name,
            phone=clean_phone,
            hashed_password=hash_password(req.password),
            is_active=True,
            token_version=1,
            origin_business_id=inv.business_id,
        )
        db.add(target_user)
        db.flush()

        db.add(
            BusinessMembership(
                business_id=inv.business_id,
                user_id=target_user.id,
                role=inv.role,
                is_active=True,
            )
        )

    inv.status = "ACCEPTED"
    inv.accepted_by_user_id = target_user.id
    inv.accepted_at = utc_now()
    refresh_raw, _ = issue_refresh_token(
        db,
        target_user.id,
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()
    db.refresh(target_user)
    _set_refresh_cookie(response, refresh_raw)

    record_audit_log(
        db=db,
        business_id=inv.business_id,
        user_id=target_user.id,
        action="ACCEPT_STAFF_INVITATION",
        entity_type="staff_invitation",
        entity_id=str(inv.id),
        details={"email": email_lower, "role": inv.role.value},
    )

    access_token = create_access_token(
        {
            "sub": str(target_user.id),
            "business_id": inv.business_id,
            "role": inv.role.value,
            "tv": target_user.token_version,
        }
    )

    return Token(
        access_token=access_token,
        token_type="bearer",
        user_id=target_user.id,
        business_id=inv.business_id,
        role=inv.role,
        business_name=biz.name,
    )


@router.get("/me", response_model=AuthStatus)
def get_current_user_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    memberships = db.query(BusinessMembership).filter(
        BusinessMembership.user_id == current_user.id,
        BusinessMembership.is_active == True
    ).all()

    business_summaries = []
    for m in memberships:
        b = db.query(Business).filter(Business.id == m.business_id).first()
        if b and b.is_active:
            business_summaries.append(BusinessSummary(
                id=b.id,
                name=b.name,
                role=m.role,
                city=b.city,
                district=b.district,
                gstin=b.gstin
            ))

    current_summary = business_summaries[0] if business_summaries else None

    return AuthStatus(
        user=UserOut(
            id=current_user.id,
            email=current_user.email,
            full_name=current_user.full_name,
            phone=current_user.phone,
            is_active=current_user.is_active,
            is_superuser=current_user.is_superuser
        ),
        current_business=current_summary,
        businesses=business_summaries
    )


@router.post("/refresh", response_model=Token)
def refresh_access_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    x_business_id: Optional[str] = Header(None, alias="X-Business-ID"),
):
    raw_cookie = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    user_id, new_refresh_raw, _row = rotate_refresh_token(
        db,
        raw_cookie,
        user_agent=request.headers.get("user-agent"),
    )

    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        revoke_all_user_refresh_tokens(db, user_id)
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive or unavailable",
        )

    memberships = (
        db.query(BusinessMembership)
        .join(Business, Business.id == BusinessMembership.business_id)
        .filter(
            BusinessMembership.user_id == user.id,
            BusinessMembership.is_active == True,
            Business.is_active == True,
        )
        .order_by(BusinessMembership.id.asc())
        .all()
    )
    if not memberships:
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active shop workspace associated with this account",
        )

    active_membership = memberships[0]
    if x_business_id and x_business_id.strip().isdigit():
        requested = next((m for m in memberships if m.business_id == int(x_business_id.strip())), None)
        if requested:
            active_membership = requested

    business = db.query(Business).filter(Business.id == active_membership.business_id).first()
    db.commit()
    _set_refresh_cookie(response, new_refresh_raw)

    access_token = create_access_token(
        {
            "sub": str(user.id),
            "business_id": active_membership.business_id,
            "role": active_membership.role.value,
            "tv": user.token_version,
        }
    )
    return Token(
        access_token=access_token,
        token_type="bearer",
        user_id=user.id,
        business_id=active_membership.business_id,
        role=active_membership.role,
        business_name=business.name if business else "SmartStock",
    )


@router.post("/logout")
def logout_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    revoke_refresh_token(db, request.cookies.get(settings.REFRESH_COOKIE_NAME))
    _clear_refresh_cookie(response)
    return {"message": "Logged out successfully"}
