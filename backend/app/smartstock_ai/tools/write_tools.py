import hashlib
import json
import logging
import math
import uuid
from datetime import date
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

from app.dependencies import TenantContext, record_audit_log
from app.models.ai import AIApproval, AIDocument, AIWorkflow, utc_now
from app.models.customer import Customer
from app.models.expense import Expense, ExpenseCategoryEnum
from app.models.inventory import MovementTypeEnum
from app.models.invoice import Invoice
from app.models.product import Product
from app.models.purchase import Supplier
from app.schemas.customer import KhataPayment
from app.schemas.purchase import POCreate, POItemCreate
from app.services.inventory_service import (
    add_batch_stock,
    deduct_batches_fefo,
    ensure_opening_batch_consistency,
    sqlite_write_guard,
)
from app.services.khata_service import record_customer_payment
from app.services.purchase_service import create_purchase_order
from app.smartstock_ai.security.guard import can_approve_action, is_tool_allowed


def _new_idempotency_key(action_type: str) -> str:
    return f"ai_{action_type.lower()}_{uuid.uuid4().hex[:16]}"


def create_approval_request(
    db: Session,
    ctx: TenantContext,
    *,
    action_type: str,
    title: str,
    summary: str,
    preview: Dict[str, Any],
    payload: Dict[str, Any],
    conversation_id: Optional[int] = None,
    task_id: Optional[int] = None,
    idempotency_key: Optional[str] = None,
) -> AIApproval:
    """Persists an immutable PENDING approval draft — NEVER mutates business data before user confirmation."""
    if not is_tool_allowed(ctx.membership.role.value, action_type):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{ctx.membership.role.value}' is not authorized to propose '{action_type}'.",
        )

    clean_key = (idempotency_key or "").strip() if idempotency_key is not None else ""
    if idempotency_key is not None and not clean_key:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="idempotency_key cannot be blank")
    if clean_key and len(clean_key) > 120:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="idempotency_key exceeds 120 characters")

    approval = AIApproval(
        business_id=ctx.business.id,
        conversation_id=conversation_id,
        task_id=task_id,
        requested_by_user_id=ctx.user.id,
        action_type=action_type,
        title=title,
        summary=summary,
        preview_json=json.dumps(preview, default=str),
        payload_json=json.dumps(payload, default=str),
        idempotency_key=clean_key or _new_idempotency_key(action_type),
        status="PENDING",
    )
    db.add(approval)
    db.flush()

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action=f"AI_PROPOSE_{action_type}",
        entity_type="ai_approval",
        entity_id=str(approval.id),
        details={"title": title, "idempotency_key": approval.idempotency_key},
    )
    return approval


def build_purchase_order_approval_draft(
    db: Session,
    ctx: TenantContext,
    *,
    supplier_id: int,
    items: List[Dict[str, Any]],
    notes: Optional[str] = None,
    conversation_id: Optional[int] = None,
    task_id: Optional[int] = None,
    language: str = "en",
) -> AIApproval:
    bid = ctx.business.id
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id, Supplier.business_id == bid).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Target supplier not found in workspace")
    if not items:
        raise HTTPException(status_code=400, detail="Purchase order draft requires at least 1 product line")

    preview_lines = []
    payload_items = []
    est_subtotal = 0.0
    est_tax = 0.0
    for it in items:
        prod = db.query(Product).filter(Product.id == int(it["product_id"]), Product.business_id == bid).first()
        if not prod:
            continue
        qty = max(1.0, float(it["quantity_ordered"]))
        unit_cost = max(0.0, float(it.get("unit_cost", prod.purchase_cost)))
        tax_rate = max(0.0, float(it.get("tax_rate_percent", 0.0)))
        line_sub = round(qty * unit_cost, 2)
        line_tax = round(line_sub * tax_rate / 100.0, 2)
        est_subtotal += line_sub
        est_tax += line_tax
        preview_lines.append({
            "product_id": prod.id,
            "product_name": prod.name,
            "current_stock": prod.current_stock,
            "unit": prod.unit,
            "quantity_ordered": qty,
            "unit_cost": unit_cost,
            "tax_rate_percent": tax_rate,
            "line_total": round(line_sub + line_tax, 2),
        })
        payload_items.append({
            "product_id": prod.id,
            "quantity_ordered": qty,
            "unit_cost": unit_cost,
            "tax_rate_percent": tax_rate,
        })

    if not payload_items:
        raise HTTPException(status_code=400, detail="No valid products resolved for Purchase Order draft")

    total_amount = round(est_subtotal + est_tax, 2)
    preview = {
        "action": "CREATE_PURCHASE_ORDER",
        "supplier_id": supplier.id,
        "supplier_name": supplier.name,
        "lead_time_days": supplier.lead_time_days,
        "line_count": len(preview_lines),
        "subtotal": round(est_subtotal, 2),
        "tax_amount": round(est_tax, 2),
        "total_amount": total_amount,
        "items": preview_lines,
        "notes": notes or "AI-prepared replenishment PO awaiting owner/manager approval",
    }
    payload = {
        "supplier_id": supplier.id,
        "items": payload_items,
        "notes": notes or "Created from approved SmartStock AI Ultra Purchase Draft",
    }
    if language == "kn":
        po_title = f"ಖರೀದಿ ಆರ್ಡರ್ ಡ್ರಾಫ್ಟ್: {supplier.name} ({len(preview_lines)} ವಸ್ತು{'ಗಳು' if len(preview_lines) > 1 else ''})"
        po_summary = f"{supplier.name} ರಿಂದ {len(preview_lines)} ವಸ್ತು(ಗಳಿಗೆ) ಒಟ್ಟು ₹{total_amount:,.2f} ಆರ್ಡರ್ (ಡೆಲಿವರಿ ~{supplier.lead_time_days} ದಿನ)."
    elif language == "hi":
        po_title = f"परचेज़ ऑर्डर ड्राफ्ट: {supplier.name} ({len(preview_lines)} आइटम)"
        po_summary = f"{supplier.name} से {len(preview_lines)} आइटम का ऑर्डर — कुल ₹{total_amount:,.2f} (लीड टाइम {supplier.lead_time_days} दिन)।"
    else:
        po_title = f"PO Draft: {supplier.name} ({len(preview_lines)} SKU{'s' if len(preview_lines) > 1 else ''})"
        po_summary = f"Order {len(preview_lines)} item(s) from {supplier.name} totaling ₹{total_amount:,.2f} (lead time {supplier.lead_time_days}d)."

    return create_approval_request(
        db=db,
        ctx=ctx,
        action_type="CREATE_PURCHASE_ORDER",
        title=po_title,
        summary=po_summary,
        preview=preview,
        payload=payload,
        conversation_id=conversation_id,
        task_id=task_id,
    )


def build_stock_adjustment_draft(
    db: Session,
    ctx: TenantContext,
    *,
    product_id: int,
    quantity_delta: float,
    reason: str,
    movement_type: str = "AUDIT_CORRECTION",
    conversation_id: Optional[int] = None,
    task_id: Optional[int] = None,
    language: str = "en",
) -> AIApproval:
    prod = db.query(Product).filter(Product.id == product_id, Product.business_id == ctx.business.id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found in workspace")
    projected_stock = round(prod.current_stock + quantity_delta, 4)
    if projected_stock < 0:
        raise HTTPException(status_code=400, detail=f"Stock adjustment would make '{prod.name}' negative ({projected_stock}).")

    preview = {
        "action": "ADJUST_STOCK",
        "product_id": prod.id,
        "product_name": prod.name,
        "unit": prod.unit,
        "before_stock": prod.current_stock,
        "quantity_delta": quantity_delta,
        "after_stock": projected_stock,
        "estimated_value_impact": round(abs(quantity_delta) * prod.purchase_cost, 2),
        "movement_type": movement_type,
        "reason": reason,
    }
    payload = {
        "product_id": prod.id,
        "quantity_delta": quantity_delta,
        "movement_type": movement_type,
        "reason": reason,
    }
    if language == "kn":
        st_title = f"ಸ್ಟಾಕ್ ತಿದ್ದುಪಡಿ: {prod.name} ({quantity_delta:+.2f} {prod.unit})"
        st_summary = f"{prod.name} ಸ್ಟಾಕ್ ಅನ್ನು {prod.current_stock} ರಿಂದ {projected_stock} {prod.unit} ಗೆ ಬದಲಾಯಿಸಿ. ಕಾರಣ: {reason}"
    elif language == "hi":
        st_title = f"स्टॉक सुधार: {prod.name} ({quantity_delta:+.2f} {prod.unit})"
        st_summary = f"{prod.name} स्टॉक {prod.current_stock} से {projected_stock} {prod.unit} करें। कारण: {reason}"
    else:
        st_title = f"Adjust Stock: {prod.name} ({quantity_delta:+.2f} {prod.unit})"
        st_summary = f"Change {prod.name} stock from {prod.current_stock} to {projected_stock} {prod.unit}. Reason: {reason}"

    return create_approval_request(
        db=db,
        ctx=ctx,
        action_type="ADJUST_STOCK",
        title=st_title,
        summary=st_summary,
        preview=preview,
        payload=payload,
        conversation_id=conversation_id,
        task_id=task_id,
    )


def build_price_update_draft(
    db: Session,
    ctx: TenantContext,
    *,
    product_id: int,
    new_selling_price: float,
    new_purchase_cost: Optional[float] = None,
    reason: str = "AI margin optimization",
    conversation_id: Optional[int] = None,
    task_id: Optional[int] = None,
    language: str = "en",
) -> AIApproval:
    prod = db.query(Product).filter(Product.id == product_id, Product.business_id == ctx.business.id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")
    if new_selling_price < 0:
        raise HTTPException(status_code=400, detail="Selling price cannot be negative")

    eff_cost = round(float(new_purchase_cost), 2) if new_purchase_cost is not None else prod.purchase_cost
    old_margin = round(((prod.selling_price - prod.purchase_cost) / prod.selling_price * 100.0), 1) if prod.selling_price > 0 else 0.0
    new_margin = round(((new_selling_price - eff_cost) / new_selling_price * 100.0), 1) if new_selling_price > 0 else 0.0

    preview = {
        "action": "UPDATE_PRODUCT_PRICE",
        "product_id": prod.id,
        "product_name": prod.name,
        "old_selling_price": prod.selling_price,
        "new_selling_price": round(new_selling_price, 2),
        "old_purchase_cost": prod.purchase_cost,
        "new_purchase_cost": eff_cost,
        "old_margin_percent": old_margin,
        "new_margin_percent": new_margin,
        "reason": reason,
    }
    payload = {
        "product_id": prod.id,
        "new_selling_price": round(new_selling_price, 2),
        "new_purchase_cost": eff_cost,
        "reason": reason,
    }
    if language == "kn":
        pu_title = f"ಬೆಲೆ ಬದಲಾವಣೆ: {prod.name} (₹{prod.selling_price} → ₹{new_selling_price:.2f})"
        pu_summary = f"'{prod.name}' ಮಾರಾಟ ಬೆಲೆಯನ್ನು ₹{prod.selling_price:,.2f} ರಿಂದ ₹{new_selling_price:,.2f} ಗೆ ಬದಲಾಯಿಸಿ (ಮಾರ್ಜಿನ್ {old_margin}% → {new_margin}%)."
    elif language == "hi":
        pu_title = f"कीमत अपडेट: {prod.name} (₹{prod.selling_price} → ₹{new_selling_price:.2f})"
        pu_summary = f"'{prod.name}' का विक्रय मूल्य ₹{prod.selling_price:,.2f} से ₹{new_selling_price:,.2f} करें (मार्जिन {old_margin}% → {new_margin}%)।"
    else:
        pu_title = f"Price Update: {prod.name} (₹{prod.selling_price} -> ₹{new_selling_price:.2f})"
        pu_summary = f"Update '{prod.name}' selling price from ₹{prod.selling_price:,.2f} to ₹{new_selling_price:,.2f} (margin {old_margin}% -> {new_margin}%)."

    return create_approval_request(
        db=db,
        ctx=ctx,
        action_type="UPDATE_PRODUCT_PRICE",
        title=pu_title,
        summary=pu_summary,
        preview=preview,
        payload=payload,
        conversation_id=conversation_id,
        task_id=task_id,
    )


def build_expense_approval_draft(
    db: Session,
    ctx: TenantContext,
    *,
    title: str,
    amount: float,
    category: str = "OTHER",
    payment_method: str = "CASH",
    notes: Optional[str] = None,
    conversation_id: Optional[int] = None,
    task_id: Optional[int] = None,
    language: str = "en",
) -> AIApproval:
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Expense amount must be positive")
    valid_cat = category.upper() if category.upper() in [e.value for e in ExpenseCategoryEnum] else "OTHER"
    preview = {
        "action": "RECORD_EXPENSE",
        "title": title.strip(),
        "amount": round(amount, 2),
        "category": valid_cat,
        "payment_method": payment_method.upper(),
        "expense_date": date.today().isoformat(),
        "notes": notes,
    }
    if language == "kn":
        ex_title = f"ವೆಚ್ಚ ದಾಖಲೆ: {title.strip()} (₹{amount:,.2f})"
        ex_summary = f"{valid_cat} ಅಡಿಯಲ್ಲಿ ₹{amount:,.2f} ವೆಚ್ಚವನ್ನು ({payment_method.upper()}) ದಾಖಲಿಸಿ."
    elif language == "hi":
        ex_title = f"खर्च दर्ज: {title.strip()} (₹{amount:,.2f})"
        ex_summary = f"{valid_cat} श्रेणी में ₹{amount:,.2f} का खर्च ({payment_method.upper()}) दर्ज करें।"
    else:
        ex_title = f"Record Expense: {title.strip()} (₹{amount:,.2f})"
        ex_summary = f"Log ₹{amount:,.2f} under {valid_cat} via {payment_method.upper()}."

    return create_approval_request(
        db=db,
        ctx=ctx,
        action_type="RECORD_EXPENSE",
        title=ex_title,
        summary=ex_summary,
        preview=preview,
        payload=preview.copy(),
        conversation_id=conversation_id,
        task_id=task_id,
    )


def build_khata_payment_draft(
    db: Session,
    ctx: TenantContext,
    *,
    customer_id: int,
    amount: float,
    payment_method: str = "CASH",
    conversation_id: Optional[int] = None,
    task_id: Optional[int] = None,
    language: str = "en",
) -> AIApproval:
    cust = db.query(Customer).filter(Customer.id == customer_id, Customer.business_id == ctx.business.id).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found in workspace")
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Khata payment amount must be positive")

    new_bal = round(max(0.0, float(cust.outstanding_balance or 0.0) - amount), 2)
    preview = {
        "action": "RECORD_KHATA_PAYMENT",
        "customer_id": cust.id,
        "customer_name": cust.name,
        "before_balance": round(float(cust.outstanding_balance or 0.0), 2),
        "payment_amount": round(amount, 2),
        "after_balance": new_bal,
        "payment_method": payment_method.upper(),
    }
    payload = {
        "customer_id": cust.id,
        "amount": round(amount, 2),
        "payment_method": payment_method.upper(),
    }
    if language == "kn":
        kh_title = f"ಖಾತಾ ಪಾವತಿ: {cust.name} (₹{amount:,.2f})"
        kh_summary = f"{cust.name} ರವರ ₹{amount:,.2f} ಪಾವತಿ ದಾಖಲಿಸಿ (ಬಾಕಿ ₹{preview['before_balance']:,.2f} → ₹{new_bal:,.2f})."
    elif language == "hi":
        kh_title = f"खाता भुगतान: {cust.name} (₹{amount:,.2f})"
        kh_summary = f"{cust.name} का ₹{amount:,.2f} भुगतान दर्ज करें (बकाया ₹{preview['before_balance']:,.2f} → ₹{new_bal:,.2f})।"
    else:
        kh_title = f"Khata Settlement: {cust.name} (₹{amount:,.2f})"
        kh_summary = f"Record ₹{amount:,.2f} payment from {cust.name} (balance ₹{preview['before_balance']:,.2f} -> ₹{new_bal:,.2f})."

    return create_approval_request(
        db=db,
        ctx=ctx,
        action_type="RECORD_KHATA_PAYMENT",
        title=kh_title,
        summary=kh_summary,
        preview=preview,
        payload=payload,
        conversation_id=conversation_id,
        task_id=task_id,
    )


def build_document_import_draft(
    db: Session,
    ctx: TenantContext,
    *,
    document: AIDocument,
    extracted: Dict[str, Any],
    conversation_id: Optional[int] = None,
    task_id: Optional[int] = None,
    language: str = "en",
) -> Optional[AIApproval]:
    matched_lines = [it for it in extracted.get("line_items", []) if it.get("matched_product_id") and float(it.get("quantity", 0)) > 0]
    if not matched_lines:
        return None
    supplier_id = extracted.get("matched_supplier_id")
    preview = {
        "action": "IMPORT_DOCUMENT_ITEMS",
        "document_id": document.id,
        "filename": document.filename,
        "document_type": document.document_type,
        "matched_supplier_id": supplier_id,
        "matched_supplier_name": extracted.get("matched_supplier_name"),
        "matched_items_count": len(matched_lines),
        "items": matched_lines[:25],
    }
    payload = {
        "document_id": document.id,
        "supplier_id": supplier_id,
        "items": [
            {
                "product_id": int(it["matched_product_id"]),
                "quantity": float(it["quantity"]),
                "unit_cost": float(it.get("unit_cost") or 0.0),
            }
            for it in matched_lines
        ],
    }
    if language == "kn":
        doc_title = f"ದಾಖಲೆಯಿಂದ ಸ್ಟಾಕ್ ಆಮದು: {document.filename}"
        doc_summary = f"{document.filename} ನಲ್ಲಿ ಗುರುತಿಸಿದ {len(matched_lines)} ವಸ್ತುಗಳನ್ನು ಸ್ಟಾಕ್‌ಗೆ ಸೇರಿಸಿ."
    elif language == "hi":
        doc_title = f"दस्तावेज़ स्टॉक आयात: {document.filename}"
        doc_summary = f"{document.filename} से {len(matched_lines)} आइटम स्टॉक में जोड़ें।"
    else:
        doc_title = f"Import Document Stock: {document.filename}"
        doc_summary = f"Receive stock & update Weighted Average Cost for {len(matched_lines)} matched SKU(s) extracted from {document.filename}."

    return create_approval_request(
        db=db,
        ctx=ctx,
        action_type="IMPORT_DOCUMENT_ITEMS",
        title=doc_title,
        summary=doc_summary,
        preview=preview,
        payload=payload,
        conversation_id=conversation_id,
        task_id=task_id,
    )


def _require_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or value is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a valid integer",
        )
    try:
        return int(value)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a valid integer",
        )


def _require_finite_float(value: Any, field_name: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a valid number",
        )
    if not math.isfinite(parsed):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be finite",
        )
    return parsed


_ALLOWED_EXPENSE_PAYMENT_METHODS = frozenset({
    "CASH",
    "UPI",
    "CARD",
    "BANK_TRANSFER",
    "NEFT",
    "IMPS",
    "CHEQUE",
    "OTHER",
})

_EDITABLE_FIELDS_BY_ACTION: Dict[str, frozenset[str]] = {
    "CREATE_PURCHASE_ORDER": frozenset({"items", "notes"}),
    "ADJUST_STOCK": frozenset({"quantity_delta", "reason", "movement_type"}),
    "UPDATE_PRODUCT_PRICE": frozenset({"new_selling_price", "new_purchase_cost"}),
    "RECORD_EXPENSE": frozenset({"title", "amount", "category", "payment_method", "expense_date", "notes"}),
    "RECORD_KHATA_PAYMENT": frozenset({"amount", "payment_method", "note"}),
    "IMPORT_DOCUMENT_ITEMS": frozenset({"items"}),
    "ENABLE_WORKFLOW": frozenset(),
}


def _merge_whitelisted_edits(
    action_type: str,
    orig_payload: Dict[str, Any],
    edited_payload: Dict[str, Any],
) -> Dict[str, Any]:
    allowed_fields = _EDITABLE_FIELDS_BY_ACTION.get(action_type)
    if allowed_fields is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported approval action type: {action_type}",
        )
    disallowed = sorted(set(edited_payload.keys()) - allowed_fields)
    if disallowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field(s) {disallowed} cannot be modified in {action_type} approval",
        )

    merged = dict(orig_payload)
    for k, v in edited_payload.items():
        if k == "items" and action_type in ("CREATE_PURCHASE_ORDER", "IMPORT_DOCUMENT_ITEMS"):
            if not isinstance(v, list) or not v:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Edited items must be a non-empty list",
                )
            orig_items = orig_payload.get("items") or []
            orig_by_pid: Dict[int, Dict[str, Any]] = {}
            for oi in orig_items:
                if isinstance(oi, dict) and oi.get("product_id") is not None:
                    orig_by_pid[int(oi["product_id"])] = oi
            allowed_item_keys = (
                {"product_id", "quantity_ordered", "unit_cost", "tax_rate_percent"}
                if action_type == "CREATE_PURCHASE_ORDER"
                else {"product_id", "quantity", "unit_cost"}
            )
            sanitized_items: List[Dict[str, Any]] = []
            for it in v:
                if not isinstance(it, dict):
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Each item must be an object")
                extra_item_keys = sorted(set(it.keys()) - allowed_item_keys)
                if extra_item_keys:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Item field(s) {extra_item_keys} cannot be modified",
                    )
                pid = _require_int(it.get("product_id"), "product_id")
                if pid not in orig_by_pid:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Cannot mutate or inject product_id {pid} outside the approved draft",
                    )
                merged_item = dict(orig_by_pid[pid])
                for ik, iv in it.items():
                    if ik != "product_id":
                        merged_item[ik] = iv
                sanitized_items.append(merged_item)
            merged["items"] = sanitized_items
        else:
            merged[k] = v
    return merged


def _prepare_and_validate_payload(
    action_type: str,
    payload_json: Optional[str],
    edited_payload: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    payload = json.loads(payload_json or "{}")
    if edited_payload is not None:
        if not isinstance(edited_payload, dict):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="edited_payload must be an object",
            )
        payload = _merge_whitelisted_edits(action_type, payload, edited_payload)

    if action_type == "CREATE_PURCHASE_ORDER":
        items = payload.get("items")
        if not isinstance(items, list) or not items:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="CREATE_PURCHASE_ORDER requires at least one item",
            )
        _require_int(payload.get("supplier_id"), "supplier_id")
        for it in items:
            if not isinstance(it, dict):
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Each PO item must be an object")
            _require_int(it.get("product_id"), "product_id")
            if _require_finite_float(it.get("quantity_ordered"), "quantity_ordered") <= 0:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="quantity_ordered must be positive")
            if _require_finite_float(it.get("unit_cost"), "unit_cost") < 0:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="unit_cost cannot be negative")
            if _require_finite_float(it.get("tax_rate_percent", 0.0), "tax_rate_percent") < 0:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="tax_rate_percent cannot be negative")

    elif action_type == "ADJUST_STOCK":
        _require_int(payload.get("product_id"), "product_id")
        qty_delta = _require_finite_float(payload.get("quantity_delta"), "quantity_delta")
        if qty_delta == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Quantity delta must be non-zero")

    elif action_type == "UPDATE_PRODUCT_PRICE":
        _require_int(payload.get("product_id"), "product_id")
        new_sp = _require_finite_float(payload.get("new_selling_price"), "new_selling_price")
        if new_sp < 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="new_selling_price cannot be negative")
        if payload.get("new_purchase_cost") is not None:
            new_pc = _require_finite_float(payload.get("new_purchase_cost"), "new_purchase_cost")
            if new_pc < 0:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="new_purchase_cost cannot be negative")

    elif action_type == "RECORD_EXPENSE":
        title = str(payload.get("title") or "").strip()
        if len(title) < 2:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Expense title must be at least 2 characters")
        if _require_finite_float(payload.get("amount"), "amount") <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Expense amount must be positive")
        raw_cat = str(payload.get("category") or "OTHER").strip().upper()
        try:
            ExpenseCategoryEnum(raw_cat)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid expense category '{raw_cat}'")
        payload["category"] = raw_cat
        raw_pm = str(payload.get("payment_method") or "CASH").strip().upper()
        if raw_pm not in _ALLOWED_EXPENSE_PAYMENT_METHODS:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid payment_method '{raw_pm}'")
        payload["payment_method"] = raw_pm
        raw_dt = payload.get("expense_date")
        if raw_dt is not None and str(raw_dt).strip() != "":
            try:
                parsed_dt = date.fromisoformat(str(raw_dt).strip())
            except ValueError:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="expense_date must be YYYY-MM-DD")
            payload["expense_date"] = parsed_dt.isoformat()

    elif action_type == "RECORD_KHATA_PAYMENT":
        _require_int(payload.get("customer_id"), "customer_id")
        if _require_finite_float(payload.get("amount"), "amount") <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Khata payment amount must be positive")
        if payload.get("invoice_id") is not None:
            _require_int(payload.get("invoice_id"), "invoice_id")

    elif action_type == "IMPORT_DOCUMENT_ITEMS":
        items = payload.get("items")
        if not isinstance(items, list) or not items:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No items to import")
        for it in items:
            if not isinstance(it, dict):
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Each import item must be an object")
            _require_int(it.get("product_id"), "product_id")
            if _require_finite_float(it.get("quantity"), "quantity") <= 0:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Import item quantity must be positive")
            if it.get("unit_cost") is not None and _require_finite_float(it.get("unit_cost"), "unit_cost") < 0:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Import unit_cost cannot be negative")

    elif action_type == "ENABLE_WORKFLOW":
        _require_int(payload.get("workflow_id"), "workflow_id")

    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported approval action type: {action_type}")

    return payload


def _execute_action_domain_writes(
    db: Session,
    ctx: TenantContext,
    idempotency_key: str,
    action_type: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Runs all domain mutations for an approved AI action inside the caller's single uncommitted transaction."""
    if action_type == "CREATE_PURCHASE_ORDER":
        po_in = POCreate(
            supplier_id=int(payload["supplier_id"]),
            notes=payload.get("notes"),
            items=[
                POItemCreate(
                    product_id=int(it["product_id"]),
                    quantity_ordered=float(it["quantity_ordered"]),
                    unit_cost=float(it["unit_cost"]),
                    tax_rate_percent=float(it.get("tax_rate_percent", 0.0)),
                )
                for it in payload["items"]
            ],
        )
        po = create_purchase_order(db, ctx.business.id, ctx.user.id, po_in, commit=False)
        return {
            "purchase_order_id": po.id,
            "po_number": po.po_number,
            "status": po.status.value,
            "total_amount": po.total_amount,
            "items_count": len(po.items),
        }

    if action_type == "ADJUST_STOCK":
        prod = (
            db.query(Product)
            .filter(
                Product.id == int(payload["product_id"]),
                Product.business_id == ctx.business.id,
            )
            .with_for_update()
            .first()
        )
        if not prod:
            raise HTTPException(status_code=404, detail="Target product not found")
        mv_type_str = payload.get("movement_type", "AUDIT_CORRECTION")
        mv_type = (
            MovementTypeEnum[mv_type_str]
            if mv_type_str in MovementTypeEnum.__members__
            else MovementTypeEnum.AUDIT_CORRECTION
        )
        qty_delta = float(payload["quantity_delta"])
        if qty_delta < 0:
            allocs = deduct_batches_fefo(
                db=db,
                business_id=ctx.business.id,
                product=prod,
                quantity_needed=abs(qty_delta),
                movement_type=mv_type,
                unit_cost=prod.purchase_cost,
                reference_type="ai_approval",
                reference_id=idempotency_key,
                reason=payload.get("reason") or "Approved via SmartStock AI Ultra",
                user_id=ctx.user.id,
                allow_expired=(mv_type == MovementTypeEnum.DAMAGE_WASTAGE),
            )
            mv = allocs[-1][2]
        else:
            ensure_opening_batch_consistency(db=db, business_id=ctx.business.id, product=prod)
            _batch, mv = add_batch_stock(
                db=db,
                business_id=ctx.business.id,
                product=prod,
                quantity=qty_delta,
                unit_cost=prod.purchase_cost,
                movement_type=mv_type,
                batch_number=f"AI-ADJ-{idempotency_key[:16]}",
                reference_type="ai_approval",
                reference_id=idempotency_key,
                reason=payload.get("reason") or "Approved via SmartStock AI Ultra",
                user_id=ctx.user.id,
            )
        db.flush()
        return {
            "movement_id": mv.id,
            "product_id": prod.id,
            "product_name": prod.name,
            "new_stock_balance": prod.current_stock,
        }

    if action_type == "UPDATE_PRODUCT_PRICE":
        prod = (
            db.query(Product)
            .filter(
                Product.id == int(payload["product_id"]),
                Product.business_id == ctx.business.id,
            )
            .with_for_update()
            .first()
        )
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found")
        old_price = prod.selling_price
        old_cost = prod.purchase_cost
        prod.selling_price = round(float(payload["new_selling_price"]), 2)
        if payload.get("new_purchase_cost") is not None:
            prod.purchase_cost = round(float(payload["new_purchase_cost"]), 2)
        db.flush()
        return {
            "product_id": prod.id,
            "product_name": prod.name,
            "old_selling_price": old_price,
            "new_selling_price": prod.selling_price,
            "old_purchase_cost": old_cost,
            "new_purchase_cost": prod.purchase_cost,
        }

    if action_type == "RECORD_EXPENSE":
        exp = Expense(
            business_id=ctx.business.id,
            category=ExpenseCategoryEnum(payload.get("category", "OTHER")),
            title=str(payload["title"]).strip(),
            amount=round(float(payload["amount"]), 2),
            payment_method=str(payload.get("payment_method", "CASH")).upper(),
            expense_date=date.fromisoformat(payload["expense_date"]) if payload.get("expense_date") else date.today(),
            notes=payload.get("notes") or f"Recorded via AI Approval {idempotency_key}",
            created_by_user_id=ctx.user.id,
        )
        db.add(exp)
        db.flush()
        return {
            "expense_id": exp.id,
            "title": exp.title,
            "amount": exp.amount,
            "category": exp.category.value,
        }

    if action_type == "RECORD_KHATA_PAYMENT":
        cust_before = (
            db.query(Customer)
            .filter(
                Customer.id == int(payload["customer_id"]),
                Customer.business_id == ctx.business.id,
            )
            .first()
        )
        old_bal = round(float(cust_before.outstanding_balance or 0.0), 2) if cust_before else 0.0
        khata_in = KhataPayment(
            amount=float(payload["amount"]),
            payment_method=str(payload.get("payment_method", "CASH")).upper(),
            note=payload.get("note") or f"Collected via AI Approval {idempotency_key}",
            invoice_id=int(payload["invoice_id"]) if payload.get("invoice_id") is not None else None,
            idempotency_key=f"ai_appr_{idempotency_key}",
        )
        payment = record_customer_payment(
            db=db,
            business_id=ctx.business.id,
            customer_id=int(payload["customer_id"]),
            user_id=ctx.user.id,
            data=khata_in,
            commit=False,
        )
        cust = payment.customer
        db.flush()
        return {
            "payment_id": payment.id,
            "customer_id": cust.id,
            "customer_name": cust.name,
            "amount_paid": round(float(payment.amount or 0), 2),
            "payment_method": payment.payment_method,
            "allocations_count": len(payment.allocations),
            "legacy_applied": round(float(payment.unallocated_legacy_applied or 0), 2),
            "previous_balance": old_bal,
            "remaining_balance": round(float(cust.outstanding_balance or 0), 2),
        }

    if action_type == "IMPORT_DOCUMENT_ITEMS":
        items = payload.get("items", [])
        product_ids = sorted({int(it["product_id"]) for it in items})
        locked_prods: Dict[int, Product] = {}
        for pid in product_ids:
            prod = (
                db.query(Product)
                .filter(Product.id == pid, Product.business_id == ctx.business.id)
                .with_for_update()
                .first()
            )
            if not prod:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Import product ID {pid} not found in workspace",
                )
            ensure_opening_batch_consistency(db=db, business_id=ctx.business.id, product=prod)
            locked_prods[pid] = prod

        updated_skus = []
        for it in items:
            pid = int(it["product_id"])
            prod = locked_prods[pid]
            qty = float(it["quantity"])
            unit_cost = float(it.get("unit_cost") or prod.purchase_cost)
            add_batch_stock(
                db=db,
                business_id=ctx.business.id,
                product=prod,
                quantity=qty,
                unit_cost=unit_cost,
                movement_type=MovementTypeEnum.PURCHASE_RECEIVE,
                batch_number=f"AI-DOC-{payload.get('document_id')}-{prod.id}",
                reference_type="ai_document",
                reference_id=str(payload.get("document_id")),
                reason=f"Imported from approved AI Document #{payload.get('document_id')}",
                user_id=ctx.user.id,
            )
            updated_skus.append(
                {
                    "product_id": prod.id,
                    "product_name": prod.name,
                    "added_qty": qty,
                    "new_stock": prod.current_stock,
                }
            )
        db.flush()
        return {"imported_count": len(updated_skus), "updated_items": updated_skus}

    if action_type == "ENABLE_WORKFLOW":
        wf = (
            db.query(AIWorkflow)
            .filter(
                AIWorkflow.id == int(payload["workflow_id"]),
                AIWorkflow.business_id == ctx.business.id,
            )
            .with_for_update()
            .first()
        )
        if not wf:
            raise HTTPException(status_code=404, detail="Workflow not found")
        wf.is_active = True
        db.flush()
        return {"workflow_id": wf.id, "name": wf.name, "is_active": True}

    raise HTTPException(status_code=400, detail=f"Unsupported approval action type: {action_type}")


def _compute_payload_hash(business_id: int, action_type: str, payload_json: Optional[str]) -> str:
    try:
        parsed = json.loads(payload_json or "{}")
        canonical = json.dumps(parsed, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        canonical = str(payload_json or "{}")
    return hashlib.sha256(f"{business_id}:{action_type}:{canonical}".encode("utf-8")).hexdigest()[:16]


def execute_approved_action(
    db: Session,
    ctx: TenantContext,
    approval: AIApproval,
    decision_note: Optional[str] = None,
    edited_payload: Optional[Dict[str, Any]] = None,
    expected_payload_hash: Optional[str] = None,
) -> AIApproval:
    """Executes an approved AIAction atomically, idempotently, and with WYSIWYS consent-hash verification."""
    approval_id = approval.id
    approval_business_id = approval.business_id
    approval_action_type = approval.action_type

    if approval_business_id != ctx.business.id:
        raise HTTPException(status_code=404, detail="Approval request not found")

    if not can_approve_action(ctx.membership.role.value, approval_action_type):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{ctx.membership.role.value}' is not authorized to approve '{approval_action_type}'.",
        )

    with sqlite_write_guard(db):
        current = (
            db.query(AIApproval)
            .filter(
                AIApproval.id == approval_id,
                AIApproval.business_id == ctx.business.id,
            )
            .first()
        )
        if not current:
            raise HTTPException(status_code=404, detail="Approval request not found")

        if current.status == "EXECUTED":
            return current
        if current.status == "EXECUTING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Approval request is currently executing; please wait and refresh",
            )
        if current.status == "REJECTED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot approve an already rejected request",
            )

        # WYSIWYS consent integrity check: verify the approved payload matches what was shown to the user
        if expected_payload_hash and not edited_payload:
            actual_hash = _compute_payload_hash(current.business_id, current.action_type, current.payload_json)
            if expected_payload_hash.strip() != actual_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Approval payload changed since preview. Please refresh and confirm the updated draft.",
                )

        effective_payload = _prepare_and_validate_payload(
            current.action_type,
            current.payload_json,
            edited_payload,
        )
        action_type = current.action_type
        key = current.idempotency_key
        claim_now = utc_now()

        # Conditional atomic claim inside the same DB transaction:
        # On PostgreSQL, UPDATE acquires a row-level exclusive lock until commit/rollback;
        # on SQLite, sqlite_write_guard serializes concurrent approvers cleanly.
        claimed_rows = (
            db.query(AIApproval)
            .filter(
                AIApproval.id == approval_id,
                AIApproval.business_id == ctx.business.id,
                AIApproval.status.in_(("PENDING", "FAILED")),
            )
            .update(
                {
                    "status": "EXECUTING",
                    "approved_by_user_id": ctx.user.id,
                    "decision_note": decision_note,
                    "decided_at": claim_now,
                },
                synchronize_session=False,
            )
        )
        db.flush()

        if claimed_rows == 0:
            db.expire_all()
            latest = (
                db.query(AIApproval)
                .filter(
                    AIApproval.id == approval_id,
                    AIApproval.business_id == ctx.business.id,
                )
                .first()
            )
            if latest and latest.status == "EXECUTED":
                return latest
            if latest and latest.status == "EXECUTING":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Approval request is currently executing; please wait and refresh",
                )
            if latest and latest.status == "REJECTED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot approve an already rejected request",
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Approval request state changed concurrently",
            )

        try:
            result = _execute_action_domain_writes(
                db=db,
                ctx=ctx,
                idempotency_key=key,
                action_type=action_type,
                payload=effective_payload,
            )

            done_now = utc_now()
            locked_appr = (
                db.query(AIApproval)
                .filter(
                    AIApproval.id == approval_id,
                    AIApproval.business_id == ctx.business.id,
                )
                .with_for_update()
                .first()
            )
            if not locked_appr:
                raise HTTPException(status_code=404, detail="Approval request not found")
            locked_appr.payload_json = json.dumps(effective_payload, default=str)
            locked_appr.status = "EXECUTED"
            locked_appr.approved_by_user_id = ctx.user.id
            locked_appr.decision_note = decision_note
            locked_appr.decided_at = done_now
            locked_appr.executed_at = done_now
            locked_appr.execution_result_json = json.dumps(result, default=str)

            record_audit_log(
                db=db,
                business_id=ctx.business.id,
                user_id=ctx.user.id,
                action=f"AI_EXECUTE_{action_type}",
                entity_type="ai_approval",
                entity_id=str(approval_id),
                details={"idempotency_key": key, "result": result},
                commit=False,
            )

            db.commit()
            db.refresh(locked_appr)
            return locked_appr

        except HTTPException:
            db.rollback()
            raise
        except Exception as exc:
            logger.exception("AI approval %s (%s) execution failed unexpectedly", approval_id, action_type)
            db.rollback()
            try:
                failed_appr = (
                    db.query(AIApproval)
                    .filter(
                        AIApproval.id == approval_id,
                        AIApproval.business_id == ctx.business.id,
                    )
                    .first()
                )
                if failed_appr and failed_appr.status != "EXECUTED":
                    failed_appr.status = "FAILED"
                    failed_appr.approved_by_user_id = ctx.user.id
                    failed_appr.decision_note = "Execution failed due to an unexpected internal processing error."
                    failed_appr.decided_at = utc_now()
                    record_audit_log(
                        db=db,
                        business_id=ctx.business.id,
                        user_id=ctx.user.id,
                        action=f"AI_FAILED_{action_type}",
                        entity_type="ai_approval",
                        entity_id=str(approval_id),
                        details={"idempotency_key": key, "error_type": type(exc).__name__},
                        commit=False,
                    )
                    db.commit()
            except Exception:
                db.rollback()
            raise HTTPException(
                status_code=400,
                detail="Execution failed safely. Please review the draft inputs and retry.",
            )


def reject_approval_action(
    db: Session,
    ctx: TenantContext,
    approval: AIApproval,
    decision_note: Optional[str] = None,
) -> AIApproval:
    approval_id = approval.id
    approval_business_id = approval.business_id
    approval_action_type = approval.action_type

    if approval_business_id != ctx.business.id:
        raise HTTPException(status_code=404, detail="Approval request not found")

    if not can_approve_action(ctx.membership.role.value, approval_action_type):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{ctx.membership.role.value}' cannot reject '{approval_action_type}' requests.",
        )

    with sqlite_write_guard(db):
        note_val = decision_note or "Rejected by user"
        now = utc_now()
        claimed_rows = (
            db.query(AIApproval)
            .filter(
                AIApproval.id == approval_id,
                AIApproval.business_id == ctx.business.id,
                AIApproval.status.in_(("PENDING", "FAILED")),
            )
            .update(
                {
                    "status": "REJECTED",
                    "approved_by_user_id": ctx.user.id,
                    "decision_note": note_val,
                    "decided_at": now,
                },
                synchronize_session=False,
            )
        )
        db.flush()

        if claimed_rows == 0:
            db.expire_all()
            latest = (
                db.query(AIApproval)
                .filter(
                    AIApproval.id == approval_id,
                    AIApproval.business_id == ctx.business.id,
                )
                .first()
            )
            if not latest:
                raise HTTPException(status_code=404, detail="Approval request not found")
            if latest.status == "REJECTED":
                return latest
            if latest.status == "EXECUTING":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot reject an action that is currently executing",
                )
            raise HTTPException(status_code=409, detail="Cannot reject an already executed action")

        updated = (
            db.query(AIApproval)
            .filter(
                AIApproval.id == approval_id,
                AIApproval.business_id == ctx.business.id,
            )
            .first()
        )
        record_audit_log(
            db=db,
            business_id=ctx.business.id,
            user_id=ctx.user.id,
            action=f"AI_REJECT_{updated.action_type}",
            entity_type="ai_approval",
            entity_id=str(updated.id),
            details={"reason": updated.decision_note},
            commit=False,
        )
        db.commit()
        db.refresh(updated)
        return updated
