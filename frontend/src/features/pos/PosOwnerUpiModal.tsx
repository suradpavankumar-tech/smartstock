import React from "react";
import { Smartphone, X } from "lucide-react";

interface PosOwnerUpiModalProps {
  isOpen: boolean;
  editOwnerPhone: string;
  setEditOwnerPhone: (val: string) => void;
  editOwnerHandle: string;
  setEditOwnerHandle: (val: string) => void;
  savingUpi: boolean;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const PosOwnerUpiModal: React.FC<PosOwnerUpiModalProps> = ({
  isOpen,
  editOwnerPhone,
  setEditOwnerPhone,
  editOwnerHandle,
  setEditOwnerHandle,
  savingUpi,
  onSubmit,
  onClose,
}) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-4">
      <div className="liquid-modal p-6 max-w-sm w-full text-[#F8FAFC] space-y-4">
        <div className="flex items-center justify-between border-b border-white/[0.08] pb-3">
          <h3 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
            <Smartphone className="w-4 h-4 text-[#7DD3FC]" />
            <span>Owner Phone Number UPI Setup</span>
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="text-[#A1AEBB] hover:text-[#F8FAFC] p-1 rounded-lg transition-colors"
            aria-label="Close UPI modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={onSubmit} className="space-y-3.5">
          <div>
            <label className="block text-xs font-semibold text-[#F8FAFC] mb-1.5">
              Owner 10-Digit Mobile Number
            </label>
            <div className="flex rounded-xl border border-white/[0.14] bg-[#080B10]/85 overflow-hidden focus-within:border-[#7DD3FC]">
              <span className="px-3 py-2 text-xs font-bold bg-white/[0.06] text-[#A1AEBB] flex items-center border-r border-white/[0.1]">
                +91
              </span>
              <input
                type="tel"
                maxLength={10}
                required
                placeholder="9845123456"
                value={editOwnerPhone}
                onChange={(e) => setEditOwnerPhone(e.target.value.replace(/\D/g, ""))}
                className="flex-1 px-3 py-2 text-sm font-mono font-bold bg-transparent text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none tabular-nums"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#F8FAFC] mb-1.5">
              UPI App Provider
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              {[
                { label: "PhonePe (@ybl)", handle: "@ybl" },
                { label: "Google Pay (@okaxis)", handle: "@okaxis" },
                { label: "Paytm (@paytm)", handle: "@paytm" },
                { label: "BHIM (@upi)", handle: "@upi" },
              ].map((p) => (
                <button
                  key={p.handle}
                  type="button"
                  onClick={() => setEditOwnerHandle(p.handle)}
                  className={`py-2 px-2.5 text-xs rounded-xl border text-left font-medium transition-all ${
                    editOwnerHandle === p.handle
                      ? "bg-[#7DD3FC]/16 text-[#7DD3FC] border-[#7DD3FC]/45 shadow-[0_0_12px_rgba(125,211,252,0.16)] font-semibold"
                      : "bg-white/[0.04] border-white/[0.1] text-[#A1AEBB] hover:text-[#F8FAFC]"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="text-[11px] text-[#A1AEBB] font-mono bg-[#7DD3FC]/[0.06] px-3 py-2 rounded-xl border border-[#7DD3FC]/25">
            Generated UPI VPA:{" "}
            <strong className="text-[#7DD3FC]">
              {editOwnerPhone ? `${editOwnerPhone}${editOwnerHandle}` : "..."}
            </strong>
          </div>

          <div className="flex gap-2.5 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="liquid-btn-secondary flex-1 py-2 rounded-xl text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={savingUpi}
              className="liquid-btn-primary flex-1 py-2 rounded-xl text-xs font-bold disabled:opacity-50"
            >
              {savingUpi ? "Saving..." : "Save & Apply QR"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
