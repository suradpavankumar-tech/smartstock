import argparse
import sys

from app.config import resolve_environment
from app.database import SessionLocal
from app.models.invoice import Invoice, InvoiceItem, InvoiceItemBatchAllocation, SalesReturn, SalesReturnItem
from app.models.inventory import StockMovement
from app.models.product import Product, ProductBatch, Category
from app.models.customer import Customer, CustomerPayment, CustomerPaymentAllocation
from app.models.purchase import Supplier, PurchaseOrder, PurchaseOrderItem, PurchaseReceipt, PurchaseReceiptItem
from app.models.expense import Expense
from app.models.anomaly import AnomalyAlert
from app.models.audit import AuditLog
from app.models.cash_shift import CashShift
from app.models.reconciliation import StockReconciliationSession, StockReconciliationItem
from app.models.business import Business


def reset(business_id: int | None = None, confirm: bool = False):
    env = resolve_environment()
    if env != "development":
        raise RuntimeError(f"reset_data.py is strictly restricted to development environments (current: {env}).")
    if not confirm:
        raise RuntimeError("Refusing destructive reset without explicit --confirm flag.")

    db = SessionLocal()
    try:
        biz = (
            db.query(Business).filter(Business.id == business_id).first()
            if business_id is not None
            else db.query(Business).first()
        )
        if not biz:
            print("No matching business found!")
            return
        biz_id = biz.id

        # Delete child financial/allocation records first to respect FK constraints
        db.query(CustomerPaymentAllocation).filter(
            CustomerPaymentAllocation.business_id == biz_id
        ).delete(synchronize_session=False)
        db.query(CustomerPayment).filter(CustomerPayment.business_id == biz_id).delete(synchronize_session=False)

        db.query(InvoiceItemBatchAllocation).filter(
            InvoiceItemBatchAllocation.business_id == biz_id
        ).delete(synchronize_session=False)

        ret_ids = [r[0] for r in db.query(SalesReturn.id).filter(SalesReturn.business_id == biz_id).all()]
        if ret_ids:
            db.query(SalesReturnItem).filter(SalesReturnItem.sales_return_id.in_(ret_ids)).delete(synchronize_session=False)
        db.query(SalesReturn).filter(SalesReturn.business_id == biz_id).delete(synchronize_session=False)

        inv_ids = [i[0] for i in db.query(Invoice.id).filter(Invoice.business_id == biz_id).all()]
        if inv_ids:
            db.query(InvoiceItem).filter(InvoiceItem.invoice_id.in_(inv_ids)).delete(synchronize_session=False)
        db.query(Invoice).filter(Invoice.business_id == biz_id).delete(synchronize_session=False)

        db.query(StockMovement).filter(StockMovement.business_id == biz_id).delete(synchronize_session=False)

        po_ids = [p[0] for p in db.query(PurchaseOrder.id).filter(PurchaseOrder.business_id == biz_id).all()]
        if po_ids:
            receipt_ids = [r[0] for r in db.query(PurchaseReceipt.id).filter(PurchaseReceipt.purchase_order_id.in_(po_ids)).all()]
            if receipt_ids:
                db.query(PurchaseReceiptItem).filter(PurchaseReceiptItem.purchase_receipt_id.in_(receipt_ids)).delete(synchronize_session=False)
            db.query(PurchaseReceipt).filter(PurchaseReceipt.purchase_order_id.in_(po_ids)).delete(synchronize_session=False)
            db.query(PurchaseOrderItem).filter(PurchaseOrderItem.purchase_order_id.in_(po_ids)).delete(synchronize_session=False)
        db.query(PurchaseOrder).filter(PurchaseOrder.business_id == biz_id).delete(synchronize_session=False)

        prod_ids = [p[0] for p in db.query(Product.id).filter(Product.business_id == biz_id).all()]
        if prod_ids:
            db.query(ProductBatch).filter(ProductBatch.product_id.in_(prod_ids)).delete(synchronize_session=False)

        rec_ids = [r[0] for r in db.query(StockReconciliationSession.id).filter(StockReconciliationSession.business_id == biz_id).all()]
        if rec_ids:
            db.query(StockReconciliationItem).filter(StockReconciliationItem.session_id.in_(rec_ids)).delete(synchronize_session=False)
        db.query(StockReconciliationSession).filter(StockReconciliationSession.business_id == biz_id).delete(synchronize_session=False)

        db.query(Product).filter(Product.business_id == biz_id).delete(synchronize_session=False)
        db.query(Category).filter(Category.business_id == biz_id).delete(synchronize_session=False)
        db.query(Customer).filter(Customer.business_id == biz_id).delete(synchronize_session=False)
        db.query(Supplier).filter(Supplier.business_id == biz_id).delete(synchronize_session=False)

        db.query(Expense).filter(Expense.business_id == biz_id).delete(synchronize_session=False)
        db.query(AnomalyAlert).filter(AnomalyAlert.business_id == biz_id).delete(synchronize_session=False)
        db.query(CashShift).filter(CashShift.business_id == biz_id).delete(synchronize_session=False)
        db.query(AuditLog).filter(AuditLog.business_id == biz_id).delete(synchronize_session=False)

        db.commit()
        print("Successfully reset all store data! Business:", biz.name, "(id:", biz.id, ") is now 100% clean.")
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Reset demo data for a SmartStock development workspace.")
    parser.add_argument("--confirm", action="store_true", help="Explicit confirmation required to delete business data.")
    parser.add_argument("--business-id", type=int, default=None, help="Target business ID to reset.")
    args = parser.parse_args()
    try:
        reset(business_id=args.business_id, confirm=args.confirm)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
