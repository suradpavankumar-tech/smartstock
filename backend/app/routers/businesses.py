from datetime import datetime, timedelta
from app.utils_time import utc_now
import hashlib
import secrets
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from app.database import get_db
from app.models.business import Business, BusinessMembership, StaffInvitation, RoleEnum
from app.models.user import User
from app.schemas.business import (
    BusinessOut,
    BusinessUpdate,
    StaffInvite,
    StaffInvitationOut,
    StaffUpdate,
    StaffPasswordReset,
    MembershipOut,
)
from app.dependencies import get_tenant_context, TenantContext, require_roles, record_audit_log
from app.services.auth_service import hash_password, revoke_all_user_refresh_tokens

router = APIRouter(prefix="/businesses", tags=["Business Workspace"])

INVITATION_TTL_HOURS = 72

@router.get("/profile", response_model=BusinessOut)
def get_business_profile(ctx: TenantContext = Depends(get_tenant_context)):
    return ctx.business

@router.put("/profile", response_model=BusinessOut)
def update_business_profile(
    data: BusinessUpdate,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db)
):
    b = ctx.business
    for key, val in data.dict(exclude_unset=True).items():
        setattr(b, key, val)
    db.commit()
    db.refresh(b)

    record_audit_log(
        db=db,
        business_id=b.id,
        user_id=ctx.user.id,
        action="UPDATE_BUSINESS_PROFILE",
        entity_type="business",
        entity_id=str(b.id),
        details=data.dict(exclude_unset=True)
    )
    return b

@router.get("/staff", response_model=List[MembershipOut])
def list_business_staff(
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db)
):
    memberships = db.query(BusinessMembership).filter(
        BusinessMembership.business_id == ctx.business.id
    ).all()

    results = []
    for m in memberships:
        u = db.query(User).filter(User.id == m.user_id).first()
        if u:
            results.append(MembershipOut(
                id=m.id,
                user_id=u.id,
                full_name=u.full_name,
                email=u.email,
                phone=u.phone,
                role=m.role,
                is_active=m.is_active,
                created_at=m.created_at
            ))
    return results

@router.get("/staff/invitations", response_model=List[StaffInvitationOut])
def list_staff_invitations(
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db)
):
    now = utc_now()
    invitations = (
        db.query(StaffInvitation)
        .filter(StaffInvitation.business_id == ctx.business.id)
        .order_by(StaffInvitation.id.desc())
        .all()
    )
    dirty = False
    for inv in invitations:
        if inv.status == "PENDING" and inv.expires_at <= now:
            inv.status = "EXPIRED"
            dirty = True
    if dirty:
        db.commit()

    return [
        StaffInvitationOut(
            id=inv.id,
            business_id=inv.business_id,
            email=inv.email,
            full_name=inv.full_name,
            phone=inv.phone,
            role=inv.role,
            status=inv.status,
            expires_at=inv.expires_at,
            created_at=inv.created_at,
        )
        for inv in invitations
    ]


@router.post("/staff", response_model=StaffInvitationOut, status_code=status.HTTP_201_CREATED)
def invite_staff_member(
    invite: StaffInvite,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER])),
    db: Session = Depends(get_db)
):
    if invite.role == RoleEnum.OWNER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot invite another user directly as Store Owner."
        )

    email_lower = invite.email.lower().strip()
    clean_phone = invite.phone.strip() if invite.phone and invite.phone.strip() else None

    # Tenant-scoped membership check ONLY (never probe global users/phones across tenants)
    existing_m = (
        db.query(BusinessMembership)
        .join(User, User.id == BusinessMembership.user_id)
        .filter(
            BusinessMembership.business_id == ctx.business.id,
            User.email == email_lower,
        )
        .first()
    )
    if existing_m:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already an employee/member of this shop"
        )

    now = utc_now()
    pending_invites = (
        db.query(StaffInvitation)
        .filter(
            StaffInvitation.business_id == ctx.business.id,
            StaffInvitation.email == email_lower,
            StaffInvitation.status == "PENDING",
        )
        .all()
    )
    has_active_pending = False
    for pending in pending_invites:
        if pending.expires_at <= now:
            pending.status = "EXPIRED"
        else:
            has_active_pending = True
    if has_active_pending:
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active pending invitation already exists for this email in your store."
        )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = now + timedelta(hours=INVITATION_TTL_HOURS)

    inv = StaffInvitation(
        business_id=ctx.business.id,
        invited_by_user_id=ctx.user.id,
        email=email_lower,
        full_name=invite.full_name.strip(),
        phone=clean_phone,
        role=invite.role,
        token_hash=token_hash,
        status="PENDING",
        expires_at=expires_at,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="CREATE_STAFF_INVITATION",
        entity_type="staff_invitation",
        entity_id=str(inv.id),
        details={"invited_email": email_lower, "role": invite.role.value, "expires_at": expires_at.isoformat()},
    )

    return StaffInvitationOut(
        id=inv.id,
        business_id=inv.business_id,
        email=inv.email,
        full_name=inv.full_name,
        phone=inv.phone,
        role=inv.role,
        status=inv.status,
        expires_at=inv.expires_at,
        created_at=inv.created_at,
        invite_token=raw_token,
        invite_url=f"/?invite={raw_token}",
        message=f"Invitation created for {inv.email}. Share the invitation link for explicit acceptance.",
    )


@router.delete("/staff/invitations/{invitation_id}")
def revoke_staff_invitation(
    invitation_id: int,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER])),
    db: Session = Depends(get_db)
):
    inv = (
        db.query(StaffInvitation)
        .filter(
            StaffInvitation.id == invitation_id,
            StaffInvitation.business_id == ctx.business.id,
        )
        .first()
    )
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staff invitation not found.")
    if inv.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot revoke invitation that is already {inv.status.lower()}."
        )

    inv.status = "REVOKED"
    inv.revoked_at = utc_now()
    db.commit()

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="REVOKE_STAFF_INVITATION",
        entity_type="staff_invitation",
        entity_id=str(inv.id),
        details={"invited_email": inv.email},
    )
    return {"message": f"Invitation for {inv.email} has been revoked."}

@router.put("/staff/{membership_id}", response_model=MembershipOut)
def update_staff_member(
    membership_id: int,
    data: StaffUpdate,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER])),
    db: Session = Depends(get_db)
):
    m = db.query(BusinessMembership).filter(
        BusinessMembership.id == membership_id,
        BusinessMembership.business_id == ctx.business.id
    ).first()
    if not m:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Staff membership record not found."
        )

    # Protection: if demoting from OWNER or deactivating an OWNER, ensure at least one active OWNER remains
    if (data.role and data.role != RoleEnum.OWNER and m.role == RoleEnum.OWNER) or (data.is_active is False and m.role == RoleEnum.OWNER):
        other_owners = db.query(BusinessMembership).filter(
            BusinessMembership.business_id == ctx.business.id,
            BusinessMembership.role == RoleEnum.OWNER,
            BusinessMembership.is_active == True,
            BusinessMembership.id != m.id
        ).count()
        if other_owners == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot demote or deactivate the only active Owner of this store."
            )

    if data.role is not None:
        m.role = data.role
    if data.is_active is not None:
        m.is_active = data.is_active

    db.commit()
    db.refresh(m)

    u = db.query(User).filter(User.id == m.user_id).first()

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="UPDATE_STAFF",
        entity_type="membership",
        entity_id=str(m.id),
        details={"target_user_id": m.user_id, "new_role": m.role.value, "is_active": m.is_active}
    )

    return MembershipOut(
        id=m.id,
        user_id=u.id,
        full_name=u.full_name,
        email=u.email,
        phone=u.phone,
        role=m.role,
        is_active=m.is_active,
        created_at=m.created_at
    )

@router.post("/staff/{membership_id}/reset-password")
def reset_staff_password(
    membership_id: int,
    data: StaffPasswordReset,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER])),
    db: Session = Depends(get_db)
):
    cleaned_password = (data.new_password or "").strip()
    if len(cleaned_password) < 8 or cleaned_password == "smartstock123":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters and cannot use default placeholder values."
        )

    m = db.query(BusinessMembership).filter(
        BusinessMembership.id == membership_id,
        BusinessMembership.business_id == ctx.business.id
    ).first()
    if not m:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Staff membership record not found."
        )

    if m.user_id == ctx.user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Use self-service change-password to update your own owner credentials."
        )
    if m.role == RoleEnum.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owners cannot reset another Owner's password."
        )

    u = db.query(User).filter(User.id == m.user_id).with_for_update().first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User account not found.")

    total_memberships = db.query(BusinessMembership).filter(BusinessMembership.user_id == u.id).count()
    owner_memberships = db.query(BusinessMembership).filter(
        BusinessMembership.user_id == u.id,
        BusinessMembership.role == RoleEnum.OWNER,
    ).count()

    if (
        u.origin_business_id != ctx.business.id
        or total_memberships != 1
        or owner_memberships > 0
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Cannot reset password for an independently registered or multi-business account. "
                "The user must use self-service password change."
            ),
        )

    u.hashed_password = hash_password(data.new_password)
    u.token_version = (u.token_version or 1) + 1
    revoke_all_user_refresh_tokens(db, u.id)
    db.commit()

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="RESET_STAFF_PASSWORD",
        entity_type="user",
        entity_id=str(u.id),
        details={"target_user_email": u.email, "role": m.role.value, "token_version": u.token_version}
    )

    return {"message": f"Login credentials for {u.full_name} have been reset successfully. Previous tokens invalidated."}

@router.delete("/staff/{membership_id}")
def remove_staff_member(
    membership_id: int,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER])),
    db: Session = Depends(get_db)
):
    m = db.query(BusinessMembership).filter(
        BusinessMembership.id == membership_id,
        BusinessMembership.business_id == ctx.business.id
    ).first()
    if not m:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Staff membership record not found."
        )

    if m.user_id == ctx.user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove your own active owner membership from the store."
        )

    if m.role == RoleEnum.OWNER:
        other_owners = db.query(BusinessMembership).filter(
            BusinessMembership.business_id == ctx.business.id,
            BusinessMembership.role == RoleEnum.OWNER,
            BusinessMembership.id != m.id
        ).count()
        if other_owners == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove the only Owner of this store."
            )

    user_id = m.user_id
    u = db.query(User).filter(User.id == user_id).first()
    user_name = u.full_name if u else f"User #{user_id}"

    db.delete(m)
    db.commit()

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="REMOVE_STAFF",
        entity_type="membership",
        entity_id=str(membership_id),
        details={"removed_user_id": user_id, "removed_name": user_name}
    )

    return {"message": f"{user_name} has been removed from this store."}
