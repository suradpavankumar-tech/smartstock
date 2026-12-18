import React from "react";
import { AlertTriangle } from "lucide-react";
import { StaffMember } from "../../types";

interface StaffDeleteConfirmModalProps {
  deletingStaff: StaffMember | null;
  deleting: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

export const StaffDeleteConfirmModal: React.FC<StaffDeleteConfirmModalProps> = ({
  deletingStaff,
  deleting,
  onConfirm,
  onClose,
}) => {
  if (!deletingStaff) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-sm p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-t-[28px] sm:rounded-2xl max-w-sm w-full p-6 shadow-2xl relative max-h-[90vh] overflow-y-auto">
        <div className="w-12 h-1 bg-slate-300 dark:bg-slate-700 rounded-full mx-auto mb-4 block sm:hidden" />
        <div className="w-12 h-12 rounded-full bg-rose-100 dark:bg-rose-950/60 text-rose-600 dark:text-rose-400 flex items-center justify-center mx-auto mb-3">
          <AlertTriangle className="w-6 h-6" />
        </div>
        <h3 className="font-bold text-base text-slate-900 dark:text-white text-center mb-1">
          Remove Employee?
        </h3>
        <p className="text-xs text-slate-500 dark:text-slate-400 text-center mb-5">
          Are you sure you want to remove <strong>{deletingStaff.full_name}</strong> from this
          store? Their login credentials will be revoked immediately.
        </p>

        <div className="flex justify-center gap-3">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 border border-slate-300 dark:border-slate-700 rounded-lg text-xs font-medium text-slate-700 dark:text-slate-300"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={deleting}
            onClick={onConfirm}
            className="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-lg text-xs font-bold disabled:opacity-50"
          >
            {deleting ? "Removing..." : "Yes, Remove"}
          </button>
        </div>
      </div>
    </div>
  );
};
