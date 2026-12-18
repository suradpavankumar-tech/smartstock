import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, Pencil, Users, X } from "lucide-react";
import { Customer } from "../../types";

export interface CustomerFormState {
  name: string;
  phone: string;
  email: string;
  address: string;
  gstin: string;
}

interface CustomerFormModalProps {
  isOpen: boolean;
  editingCustomer: Customer | null;
  form: CustomerFormState;
  setForm: (next: CustomerFormState) => void;
  submitting: boolean;
  error: string | null;
  cancelLabel: string;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const CustomerFormModal: React.FC<CustomerFormModalProps> = ({
  isOpen,
  editingCustomer,
  form,
  setForm,
  submitting,
  error,
  cancelLabel,
  onSubmit,
  onClose,
}) => {
  if (!isOpen) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-md w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-[#080B10] border border-[#5EEAD4]/40 text-[#6EE7B7] flex items-center justify-center shrink-0">
              {editingCustomer ? <Pencil className="w-4 h-4" /> : <Users className="w-4 h-4" />}
            </div>
            <div>
              <h2 className="text-sm font-bold text-[#F8FAFC]">
                {editingCustomer ? "Edit Customer Profile" : "Add Customer"}
              </h2>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Contact info for GST billing, WhatsApp receipts &amp; Khata ledger.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close customer modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="p-2.5 rounded-xl bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={onSubmit} className="space-y-3.5 text-xs">
          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Full Customer Name *
            </label>
            <input
              type="text"
              required
              autoFocus
              placeholder="e.g., Basavaraj Angadi"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="w-full px-3 py-2 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                Mobile Number
              </label>
              <input
                type="tel"
                placeholder="9845012345"
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                className="w-full px-3 py-2 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-xs font-mono text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                GSTIN (B2B)
              </label>
              <input
                type="text"
                placeholder="29XXXXX0000X1ZX"
                value={form.gstin}
                onChange={(e) => setForm({ ...form, gstin: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-xs font-mono text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Email Address (Optional)
            </label>
            <input
              type="email"
              placeholder="customer@example.com"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="w-full px-3 py-2 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Address / Village / Landmark
            </label>
            <textarea
              rows={2}
              placeholder="Main Bazaar, Haveri"
              value={form.address}
              onChange={(e) => setForm({ ...form, address: e.target.value })}
              className="w-full px-3 py-2 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div className="pt-3 flex justify-end gap-2.5 border-t border-white/[0.08]">
            <button
              type="button"
              onClick={onClose}
              className="liquid-btn-secondary px-4 py-2 rounded-xl text-xs font-semibold"
            >
              {cancelLabel}
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="liquid-btn-primary px-5 py-2 rounded-xl text-xs font-bold disabled:opacity-50"
            >
              {submitting ? "Saving..." : editingCustomer ? "Save Changes" : "Save Customer"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};
