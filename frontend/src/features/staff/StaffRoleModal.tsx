import React from "react";
import { ShieldCheck, ShoppingBag, X } from "lucide-react";
import { Role, StaffMember } from "../../types";

interface StaffRoleModalProps {
  editingStaff: StaffMember | null;
  newSelectedRole: Role;
  setNewSelectedRole: (role: Role) => void;
  updatingRole: boolean;
  onUpdateRole: () => void;
  onClose: () => void;
}

export const StaffRoleModal: React.FC<StaffRoleModalProps> = ({
  editingStaff,
  newSelectedRole,
  setNewSelectedRole,
  updatingRole,
  onUpdateRole,
  onClose,
}) => {
  if (!editingStaff) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-sm p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-t-[28px] sm:rounded-2xl max-w-md w-full p-6 shadow-2xl relative max-h-[90vh] overflow-y-auto">
        <div className="w-12 h-1 bg-slate-300 dark:bg-slate-700 rounded-full mx-auto mb-4 block sm:hidden" />
        <button
          onClick={onClose}
          className="absolute right-4 top-4 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
          aria-label="Close role modal"
        >
          <X className="w-5 h-5" />
        </button>

        <h3 className="font-bold text-base text-slate-900 dark:text-white mb-1">
          Change Employee Role
        </h3>
        <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
          Update access privileges for <strong>{editingStaff.full_name}</strong> (
          {editingStaff.email}).
        </p>

        <div className="space-y-3 mb-5">
          <label
            onClick={() => setNewSelectedRole("CASHIER")}
            className={`flex items-start gap-3 p-3.5 rounded-xl border cursor-pointer transition-all ${
              newSelectedRole === "CASHIER"
                ? "border-emerald-500 bg-emerald-50/50 dark:bg-emerald-950/30 ring-2 ring-emerald-500/20"
                : "border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50"
            }`}
          >
            <ShoppingBag className="w-5 h-5 text-emerald-600 mt-0.5 shrink-0" />
            <div>
              <div className="font-bold text-xs text-slate-900 dark:text-white">
                Counter Cashier (ಕ್ಯಾಷಿಯರ್)
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                Fast POS billing &amp; Khata ledger. Wholesale costs &amp; margins hidden.
              </div>
            </div>
          </label>

          <label
            onClick={() => setNewSelectedRole("MANAGER")}
            className={`flex items-start gap-3 p-3.5 rounded-xl border cursor-pointer transition-all ${
              newSelectedRole === "MANAGER"
                ? "border-blue-500 bg-blue-50/50 dark:bg-blue-950/30 ring-2 ring-blue-500/20"
                : "border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50"
            }`}
          >
            <ShieldCheck className="w-5 h-5 text-blue-600 mt-0.5 shrink-0" />
            <div>
              <div className="font-bold text-xs text-slate-900 dark:text-white">
                Store Manager (ಮ್ಯಾನೇಜರ್)
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                Manage inventory, purchase orders, receiving, and daily store expenses.
              </div>
            </div>
          </label>
        </div>

        <div className="flex justify-end gap-3 pt-3 border-t border-slate-200 dark:border-slate-800">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 border border-slate-300 dark:border-slate-700 rounded-lg text-xs font-medium text-slate-700 dark:text-slate-300"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={updatingRole || newSelectedRole === editingStaff.role}
            onClick={onUpdateRole}
            className="px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white rounded-lg text-xs font-bold disabled:opacity-50 flex items-center gap-2"
          >
            {updatingRole ? "Saving..." : "Save Role"}
          </button>
        </div>
      </div>
    </div>
  );
};
