import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, AlertTriangle, X } from "lucide-react";

export interface ArchiveTarget {
  type: "product" | "category";
  id: number;
  name: string;
}

interface ArchiveConfirmModalProps {
  target: ArchiveTarget | null;
  archiving: boolean;
  error: string | null;
  onConfirm: () => void;
  onClose: () => void;
}

export const ArchiveConfirmModal: React.FC<ArchiveConfirmModalProps> = ({
  target,
  archiving,
  error,
  onConfirm,
  onClose,
}) => {
  if (!target) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-center justify-center p-4">
      <div className="liquid-modal max-w-md w-full p-6 text-[#F8FAFC] space-y-4">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-[#FB7185]/15 border border-[#FB7185]/40 text-[#FB7185] flex items-center justify-center shrink-0">
              <AlertTriangle className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#F8FAFC]">
                Archive {target.type === "product" ? "Product" : "Category"}
              </h3>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5 truncate max-w-[260px]">
                {target.name}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close archive dialog"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <p className="text-xs text-[#A1AEBB] leading-relaxed">
          {target.type === "product"
            ? `Archive '${target.name}'? It will be hidden from POS and active stock lists while preserving historical invoice & ledger records.`
            : `Archive category '${target.name}'? Existing products remain intact and historical invoices are unaffected.`}
        </p>

        {error && (
          <div className="p-2.5 rounded-xl bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-white/[0.08]">
          <button
            type="button"
            onClick={onClose}
            className="liquid-btn-secondary px-4 py-2 rounded-xl text-xs font-semibold"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={archiving}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-[#FB7185] text-[#080B10] hover:bg-[#FB7185]/90 transition-colors disabled:opacity-50"
          >
            {archiving ? "Archiving..." : "Confirm Archive"}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
};
