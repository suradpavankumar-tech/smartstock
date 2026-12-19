import { PaymentMethod, Product } from "../../types";

export interface CartItem {
  product: Product;
  quantity: number;
  unit_price: number;
  discount_amount: number;
  requested_value?: number;
}

export type CatalogFilter = "ALL" | "IN_STOCK" | "LOW_STOCK";

export interface HeldBill {
  id: string;
  heldAt: string;
  cart: CartItem[];
  customerName: string;
  customerPhone: string;
  paymentMethod: PaymentMethod;
  overallDiscount: number;
  notes: string;
}
