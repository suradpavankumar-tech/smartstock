import React, { useState, useEffect } from "react";
import { X, Tag, Plus, Trash2, Power, AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import { PromoCode, PromoCodeCreateRequest } from "../../types";
import { api } from "../../services/api";
import { getErrorMessage } from "../../utils/errors";

interface PromoManagementModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const PromoManagementModal: React.FC<PromoManagementModalProps> = ({ isOpen, onClose }) => {
  const [promos, setPromos] = useState<PromoCode[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [code, setCode] = useState("");
  const [description, setDescription] = useState("");
  const [discountType, setDiscountType] = useState<"PERCENT" | "FIXED">("PERCENT");
  const [discountValue, setDiscountValue] = useState("10");
  const [minOrderAmount, setMinOrderAmount] = useState("0");
  const [maxDiscount, setMaxDiscount] = useState("");
  const [usageLimit, setUsageLimit] = useState("");

  const loadPromos = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getPromos();
      setPromos(data);
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to load promo codes"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      loadPromos();
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanedCode = code.trim().toUpperCase();
    const numericVal = parseFloat(discountValue);
    if (cleanedCode.length < 2) {
      setError("Promo code must be at least 2 characters.");
      return;
    }
    if (!Number.isFinite(numericVal) || numericVal <= 0) {
      setError("Discount value must be greater than 0.");
      return;
    }
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const payload: PromoCodeCreateRequest = {
        code: cleanedCode,
        description: description.trim() || undefined,
        discount_type: discountType,
        discount_value: numericVal,
        min_order_amount: parseFloat(minOrderAmount) || 0,
        max_discount: maxDiscount.trim() ? parseFloat(maxDiscount) : undefined,
        usage_limit: usageLimit.trim() ? parseInt(usageLimit, 10) : undefined,
        is_active: true,
      };
      await api.createPromo(payload);
      setCode("");
      setDescription("");
      setDiscountValue("10");
      setMinOrderAmount("0");
      setMaxDiscount("");
      setUsageLimit("");
      setSuccessMsg(`Created promo ${cleanedCode}`);
      await loadPromos();
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to create promo code"));
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (promo: PromoCode) => {
    setError(null);
    try {
      await api.updatePromo(promo.id, { is_active: !promo.is_active });
      await loadPromos();
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to update promo status"));
    }
  };

  const handleDelete = async (promo: PromoCode) => {
    setError(null);
    setSuccessMsg(null);
    try {
      const res = await api.deletePromo(promo.id);
      setSuccessMsg(res.message);
      await loadPromos();
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to remove promo code"));
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-end sm:items-center justify-center p-0 sm:p-4 overflow-y-auto pb-[calc(1rem+env(safe-area-inset-bottom,0px))]">
      <div className="liquid-modal max-w-2xl w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-2">
            <Tag className="w-4 h-4 text-[#6EE7B7]" />
            <h2 className="font-bold text-sm text-[#F8FAFC]">Promo Codes &amp; Campaigns</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg transition-colors"
            aria-label="Close promo manager"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}
        {successMsg && (
          <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#6EE7B7]/12 border border-[#6EE7B7]/35 text-[#6EE7B7] text-xs">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
        )}

        <form onSubmit={handleCreate} className="p-3.5 rounded-xl bg-white/[0.03] border border-white/[0.08] space-y-3">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
            New Promo Code
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <input
              type="text"
              placeholder="Code (e.g. DIWALI10)"
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              className="px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.12] text-xs font-mono text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#5EEAD4]"
              required
            />
            <select
              value={discountType}
              onChange={(e) => setDiscountType(e.target.value as "PERCENT" | "FIXED")}
              aria-label="Discount type"
              className="px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.12] text-xs text-[#F8FAFC] focus:outline-none focus:border-[#5EEAD4]"
            >
              <option value="PERCENT">Percentage (%)</option>
              <option value="FIXED">Flat Amount (₹)</option>
            </select>
            <input
              type="number"
              min="0.01"
              step="0.01"
              placeholder={discountType === "PERCENT" ? "Discount %" : "Discount ₹"}
              value={discountValue}
              onChange={(e) => setDiscountValue(e.target.value)}
              className="px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.12] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#5EEAD4] tabular-nums"
              required
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
            <input
              type="number"
              min="0"
              step="0.01"
              placeholder="Min Order ₹"
              value={minOrderAmount}
              onChange={(e) => setMinOrderAmount(e.target.value)}
              className="px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.12] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#5EEAD4] tabular-nums"
            />
            <input
              type="number"
              min="0"
              step="0.01"
              placeholder="Max Cap ₹ (opt)"
              value={maxDiscount}
              onChange={(e) => setMaxDiscount(e.target.value)}
              className="px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.12] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#5EEAD4] tabular-nums"
            />
            <input
              type="number"
              min="1"
              step="1"
              placeholder="Usage Limit (opt)"
              value={usageLimit}
              onChange={(e) => setUsageLimit(e.target.value)}
              className="px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.12] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#5EEAD4] tabular-nums"
            />
            <button
              type="submit"
              disabled={saving}
              className="liquid-btn-primary px-3 py-2 rounded-xl text-xs font-bold flex items-center justify-center gap-1.5 disabled:opacity-50"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>{saving ? "Saving..." : "Create"}</span>
            </button>
          </div>
          <input
            type="text"
            placeholder="Optional description (e.g. Festive loyalty campaign)"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="w-full px-3 py-1.5 rounded-xl bg-[#080B10]/65 border border-white/[0.08] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/55 focus:outline-none focus:border-[#5EEAD4]"
          />
        </form>

        <div className="space-y-2">
          <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
            <span>Configured Promo Codes ({promos.length})</span>
            <button
              type="button"
              onClick={loadPromos}
              className="inline-flex items-center gap-1 text-[#7DD3FC] hover:underline"
            >
              <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
              <span>Refresh</span>
            </button>
          </div>

          {promos.length === 0 ? (
            <div className="py-6 text-center text-xs text-[#A1AEBB] rounded-xl border border-dashed border-white/[0.1]">
              No promo codes created yet. Create one above to apply at POS checkout.
            </div>
          ) : (
            <div className="divide-y divide-white/[0.08] rounded-xl border border-white/[0.08] overflow-hidden">
              {promos.map((p) => (
                <div key={p.id} className="px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 bg-white/[0.02]">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-xs text-[#6EE7B7]">{p.code}</span>
                      <span className="text-[11px] font-semibold text-[#F8FAFC] tabular-nums">
                        {p.discount_type === "PERCENT"
                          ? `${p.discount_value}% OFF`
                          : `₹${p.discount_value.toFixed(0)} OFF`}
                      </span>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded font-semibold ${
                          p.is_active
                            ? "bg-[#6EE7B7]/15 text-[#6EE7B7]"
                            : "bg-white/[0.06] text-[#A1AEBB]"
                        }`}
                      >
                        {p.is_active ? "Active" : "Inactive"}
                      </span>
                    </div>
                    <div className="text-[11px] text-[#A1AEBB] tabular-nums">
                      Min ₹{p.min_order_amount.toFixed(0)}
                      {p.max_discount ? ` • Max cap ₹${p.max_discount.toFixed(0)}` : ""}
                      {` • Used ${p.times_used}${p.usage_limit ? `/${p.usage_limit}` : ""}`}
                      {p.description ? ` — ${p.description}` : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => handleToggleActive(p)}
                      title={p.is_active ? "Deactivate" : "Activate"}
                      className="p-1.5 rounded-lg border border-white/[0.1] text-[#A1AEBB] hover:text-[#7DD3FC] transition-colors"
                    >
                      <Power className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDelete(p)}
                      title="Delete or Deactivate"
                      className="p-1.5 rounded-lg border border-white/[0.1] text-[#A1AEBB] hover:text-[#FB7185] transition-colors"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
