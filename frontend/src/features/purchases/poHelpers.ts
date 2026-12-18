import { POStatus } from "../../types";

export type POStatusTab = "ALL" | "ORDERED" | "PARTIALLY_RECEIVED" | "COMPLETED";

export interface DraftOrderItem {
  product_id: number;
  quantity: number;
  cost: number;
  tax_rate_percent: number;
}

export interface ReceiveInputEntry {
  qty: number;
  batch?: string;
  expiry?: string;
}

export const toLocalISODate = (dateObj: Date): string => {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, "0");
  const d = String(dateObj.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
};

export const addDaysLocalISO = (baseIso: string, days: number): string => {
  const [y, m, d] = baseIso.split("-").map(Number);
  const dt = new Date(y, (m || 1) - 1, d || 1);
  dt.setDate(dt.getDate() + Math.max(0, days));
  return toLocalISODate(dt);
};

export const STATUS_CONFIG: Record<POStatus, { badge: string; dot: string; label: string }> = {
  DRAFT: {
    badge: "bg-white/[0.06] text-[#A1AEBB] border-white/[0.15]",
    dot: "bg-[#A1AEBB]",
    label: "Draft",
  },
  ORDERED: {
    badge: "bg-[#FBBF24]/12 text-[#FBBF24] border-[#FBBF24]/35",
    dot: "bg-[#FBBF24]",
    label: "Ordered",
  },
  PARTIALLY_RECEIVED: {
    badge: "bg-[#7DD3FC]/12 text-[#7DD3FC] border-[#7DD3FC]/35",
    dot: "bg-[#7DD3FC]",
    label: "Partial",
  },
  COMPLETED: {
    badge: "bg-[#6EE7B7]/12 text-[#6EE7B7] border-[#6EE7B7]/35",
    dot: "bg-[#6EE7B7]",
    label: "Completed",
  },
  CANCELLED: {
    badge: "bg-[#FB7185]/12 text-[#FB7185] border-[#FB7185]/35",
    dot: "bg-[#FB7185]",
    label: "Cancelled",
  },
};
