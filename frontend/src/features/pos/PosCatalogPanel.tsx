import React from "react";
import { Camera, Search, X } from "lucide-react";
import { Product } from "../../types";
import { KannadaText } from "../../components/common/KannadaText";
import { CartItem, CatalogFilter } from "./posTypes";

interface PosCatalogPanelProps {
  mobilePosTab: "catalog" | "cart";
  setMobilePosTab: (tab: "catalog" | "cart") => void;
  searchInputRef: React.RefObject<HTMLInputElement | null>;
  searchQuery: string;
  setSearchQuery: (q: string) => void;
  filteredProducts: Product[];
  products: Product[];
  catalogProducts: Product[];
  catalogFilter: CatalogFilter;
  setCatalogFilter: (filter: CatalogFilter) => void;
  inStockCount: number;
  lowStockCount: number;
  cart: CartItem[];
  grandTotal: number;
  language: string;
  tData: (val: string) => string;
  formatMoney: (amount: number) => string;
  formatCartQty: (qty: number) => string;
  onBarcodeScanSubmit: (query: string) => void;
  onOpenCameraScanner: () => void;
  onAddToCart: (product: Product) => void;
}

export const PosCatalogPanel: React.FC<PosCatalogPanelProps> = ({
  mobilePosTab,
  setMobilePosTab,
  searchInputRef,
  searchQuery,
  setSearchQuery,
  filteredProducts,
  products,
  catalogProducts,
  catalogFilter,
  setCatalogFilter,
  inStockCount,
  lowStockCount,
  cart,
  grandTotal,
  language,
  formatMoney,
  formatCartQty,
  onBarcodeScanSubmit,
  onOpenCameraScanner,
  onAddToCart,
}) => {
  const isKn = language === "kn";

  return (
    <div
      className={`lg:col-span-6 flex flex-col min-h-0 ${
        mobilePosTab === "catalog" ? "flex" : "hidden lg:flex"
      }`}
    >
      <div className="px-5 pt-3.5 pb-2.5 border-b border-white/[0.08] space-y-2.5 shrink-0">
        <div className="relative flex gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-[#A1AEBB]" />
            <input
              ref={searchInputRef}
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && searchQuery.trim()) {
                  e.preventDefault();
                  onBarcodeScanSubmit(searchQuery);
                }
              }}
              placeholder={
                isKn
                  ? "ಬಾರ್‌ಕೋಡ್ ಸ್ಕ್ಯಾನ್ ಮಾಡಿ ಅಥವಾ ವಸ್ತು ಹುಡುಕಿ (Enter ಒತ್ತಿ)..."
                  : "Scan barcode or search product / SKU (Enter to add)..."
              }
              className="w-full pl-10 pr-9 py-2 text-xs rounded-xl bg-[#080B10]/75 border border-white/[0.14] text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-[#A1AEBB] hover:text-[#F8FAFC]"
                aria-label="Clear search"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={onOpenCameraScanner}
            className="liquid-btn-secondary px-3 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 shrink-0"
            title={
              isKn
                ? "ಕ್ಯಾಮೆರಾ ಮೂಲಕ ಬಾರ್‌ಕೋಡ್ ಸ್ಕ್ಯಾನ್ ಮಾಡಿ"
                : "Scan barcodes and QR codes with your camera"
            }
          >
            <Camera className="w-4 h-4 text-[#5EEAD4]" />
            <span className="hidden sm:inline">{isKn ? "ಸ್ಕ್ಯಾನ್" : "Scan"}</span>
          </button>
        </div>

        {searchQuery.trim() && (
          <div className="max-h-52 overflow-y-auto divide-y divide-white/[0.06] border border-[#5EEAD4]/30 rounded-2xl bg-[#111722]/95 backdrop-blur-2xl shadow-[0_18px_45px_rgba(0,0,0,0.85)]">
            {filteredProducts.length === 0 ? (
              <div className="p-3.5 text-center text-xs text-[#A1AEBB]">
                {isKn
                  ? `"${searchQuery}" ಗೆ ಯಾವುದೇ ವಸ್ತು ಸಿಗಲಿಲ್ಲ`
                  : `No matching products found for "${searchQuery}"`}
              </div>
            ) : (
              filteredProducts.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => onAddToCart(p)}
                  className="w-full px-3.5 py-2.5 text-left text-xs flex items-center justify-between hover:bg-[#5EEAD4]/[0.08] transition-colors"
                >
                  <div className="min-w-0 pr-3">
                    <div className="font-semibold text-[#F8FAFC] truncate">
                      <KannadaText text={p.name} />
                    </div>
                    <div className="text-[10px] text-[#A1AEBB] font-mono">
                      SKU: {p.sku || "-"} • Barcode: {p.barcode || "-"}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="font-bold text-[#6EE7B7] tabular-nums">
                      {formatMoney(p.selling_price)}
                    </div>
                    <div
                      className={`text-[10px] font-medium tabular-nums ${
                        p.current_stock <= 0
                          ? "text-[#FB7185]"
                          : p.current_stock <= p.reorder_threshold
                          ? "text-[#FBBF24]"
                          : "text-[#A1AEBB]"
                      }`}
                    >
                      {isKn ? "ದಾಸ್ತಾನು:" : "Stock:"} {p.current_stock}{" "}
                      <KannadaText text={p.unit} />
                    </div>
                  </div>
                </button>
              ))
            )}
          </div>
        )}

        <div className="flex items-center justify-between gap-3 pt-0.5">
          <div className="flex items-center gap-4 text-[11px] font-semibold">
            {(
              [
                { key: "ALL", label: `${isKn ? "ಎಲ್ಲಾ" : "All"} (${products.length})` },
                {
                  key: "IN_STOCK",
                  label: `${isKn ? "ದಾಸ್ತಾನಿನಲ್ಲಿ" : "In Stock"} (${inStockCount})`,
                },
                {
                  key: "LOW_STOCK",
                  label: `${isKn ? "ಕಡಿಮೆ / ಖಾಲಿ" : "Low / Out"} (${lowStockCount})`,
                },
              ] as const
            ).map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setCatalogFilter(tab.key)}
                className={`pb-1.5 relative transition-all ${
                  catalogFilter === tab.key
                    ? "text-[#F8FAFC] font-bold"
                    : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                }`}
              >
                {tab.label}
                {catalogFilter === tab.key && (
                  <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#6EE7B7] rounded-full shadow-[0_0_8px_#5EEAD4]" />
                )}
              </button>
            ))}
          </div>
          <span className="text-[10px] text-[#A1AEBB] hidden sm:inline">
            {isKn ? "ಬಿಲ್‌ಗೆ ಸೇರಿಸಲು ಒತ್ತಿ" : "Tap item to bill"}
          </span>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto bg-[#080B10]/25">
        {catalogProducts.length === 0 ? (
          <div className="h-full flex items-center justify-center p-8 text-xs text-[#A1AEBB]">
            {isKn
              ? "ಈ ಫಿಲ್ಟರ್‌ಗೆ ಯಾವುದೇ ವಸ್ತುಗಳಿಲ್ಲ."
              : "No products match this stock filter."}
          </div>
        ) : (
          <div className="grid grid-cols-2 xl:grid-cols-2 border-b border-white/[0.06]">
            {catalogProducts.map((p) => {
              const isOutOfStock = p.current_stock <= 0;
              const isLowStock = !isOutOfStock && p.current_stock <= p.reorder_threshold;
              const inCart = cart.find((c) => c.product.id === p.id);
              const formattedCartQty = inCart ? formatCartQty(inCart.quantity) : null;

              return (
                <button
                  key={p.id}
                  type="button"
                  disabled={isOutOfStock}
                  onClick={() => onAddToCart(p)}
                  style={{
                    boxShadow: inCart
                      ? "inset 2px 0 0 0 #5EEAD4, inset -1px -1px 0 0 rgba(255, 255, 255, 0.06)"
                      : "inset -1px -1px 0 0 rgba(255, 255, 255, 0.06)",
                  }}
                  className={`px-4 py-2.5 text-left flex flex-col justify-between min-h-[76px] transition-all relative ${
                    isOutOfStock
                      ? "opacity-40 cursor-not-allowed bg-[#080B10]/40"
                      : inCart
                      ? "bg-[#5EEAD4]/[0.07] hover:bg-[#5EEAD4]/[0.12] active:scale-[0.99]"
                      : "hover:bg-white/[0.04] active:scale-[0.99]"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-[#F8FAFC] leading-snug line-clamp-2">
                        <KannadaText text={p.name} />
                      </div>
                      <div className="text-[10px] text-[#A1AEBB] mt-0.5 truncate font-mono">
                        <KannadaText text={p.unit} />
                        {p.sku ? ` • ${p.sku}` : ""}
                      </div>
                    </div>

                    {formattedCartQty && (
                      <span className="px-1.5 py-0.5 rounded-md text-[10px] font-bold bg-[#6EE7B7]/18 text-[#6EE7B7] border border-[#5EEAD4]/40 tabular-nums shrink-0">
                        ×{formattedCartQty}
                      </span>
                    )}
                  </div>

                  <div className="mt-2.5 flex items-baseline justify-between gap-2">
                    <span className="text-sm font-bold text-[#6EE7B7] tabular-nums">
                      {formatMoney(p.selling_price)}
                    </span>
                    <span
                      className={`text-[10px] font-medium tabular-nums ${
                        isOutOfStock
                          ? "text-[#FB7185]"
                          : isLowStock
                          ? "text-[#FBBF24]"
                          : "text-[#A1AEBB]"
                      }`}
                    >
                      {isOutOfStock
                        ? isKn
                          ? "ದಾಸ್ತಾನು ಖಾಲಿ"
                          : "Out of stock"
                        : `${p.current_stock} ${isKn ? "ಲಭ್ಯ" : "avail"}`}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        )}

        {cart.length > 0 && (
          <div
            className="lg:hidden sticky bottom-2 mx-2 my-2 p-3 rounded-2xl bg-gradient-to-r from-[#5EEAD4] to-[#6EE7B7] text-[#080B10] shadow-[0_8px_25px_rgba(94,234,212,0.45)] flex items-center justify-between z-20 font-bold active:scale-[0.98] transition-transform cursor-pointer"
            onClick={() => setMobilePosTab("cart")}
          >
            <div className="flex items-center gap-2">
              <span className="w-6 h-6 rounded-full bg-[#080B10] text-[#6EE7B7] flex items-center justify-center text-xs font-black">
                {cart.length}
              </span>
              <span className="text-xs">
                {isKn ? "ಒಟ್ಟು:" : "Total:"} ₹{grandTotal.toFixed(2)}
              </span>
            </div>
            <span className="text-xs flex items-center gap-1 font-extrabold">
              {isKn ? "ಬಿಲ್ ಪರಿಶೀಲಿಸಿ →" : "Review & Pay →"}
            </span>
          </div>
        )}
      </div>
    </div>
  );
};
