import { Product } from "../../types";

export interface CartItem {
  product: Product;
  quantity: number;
  unit_price: number;
  discount_amount: number;
  requested_value?: number;
}

export type CatalogFilter = "ALL" | "IN_STOCK" | "LOW_STOCK";
