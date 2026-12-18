import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, X } from "lucide-react";

interface QuickSupplierModalProps {
  isOpen: boolean;
  name: string;
  setName: (val: string) => void;
  phone: string;
  setPhone: (val: string) => void;
  gstin: string;
  setGstin: (val: string) => void;
  leadTime: number;
  setLeadTime: (val: number) => void;
  saving: boolean;
  error: string | null;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const QuickSupplierModal: React.FC<QuickSupplierModalProps> = ({
  isOpen,
  name,
  setName,
  phone,
  setPhone,
  gstin,
  setGstin,
  leadTime,
  setLeadTime,
  saving,
  error,
  onSubmit,
  onClose,
}) => {
  if (!isOpen) return null;

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center bg-[#080B10]/85 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-sm w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div>
            <h3 className="text-sm font-bold text-[#F8FAFC]">Quick Add Supplier</h3>
            <p className="text-[11px] text-[#A1AEBB] mt-0.5">
              Register vendor to assign immediately to this PO.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close quick add supplier"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="p-2.5 rounded-xl bg-[#FB7185]/15 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={onSubmit} className="space-y-3.5 text-xs">
          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
              Supplier / Firm Name *
            </label>
            <input
              type="text"
              required
              placeholder="e.g. Haveri FMCG Distributors"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
                Phone (WhatsApp)
              </label>
              <input
                type="tel"
                placeholder="9845012345"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] placeholder-[#A1AEBB]/50 font-mono focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
                Lead Time (Days)
              </label>
              <input
                type="number"
                min="1"
                max="60"
                value={leadTime}
                onChange={(e) => setLeadTime(parseInt(e.target.value) || 3)}
                className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] font-mono tabular-nums focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
              GSTIN (Optional)
            </label>
            <input
              type="text"
              placeholder="29AAAAA0000A1Z5"
              value={gstin}
              onChange={(e) => setGstin(e.target.value.toUpperCase())}
              className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] placeholder-[#A1AEBB]/50 font-mono uppercase focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div className="flex justify-end gap-2.5 pt-3 border-t border-white/[0.08]">
            <button
              type="button"
              onClick={onClose}
              className="liquid-btn-secondary px-4 py-2 rounded-xl text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving || !name.trim()}
              className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold disabled:opacity-50"
            >
              {saving ? "Saving..." : "Save & Select"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};
