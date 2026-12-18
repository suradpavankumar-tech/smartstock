import React from "react";
import { Plus, RefreshCw, ShieldCheck, ShoppingBag, UserCheck, X } from "lucide-react";
import { Role } from "../../types";

export interface StaffInviteFormState {
  full_name: string;
  email: string;
  phone: string;
  role: Role;
}

interface StaffInviteModalProps {
  isOpen: boolean;
  inviteForm: StaffInviteFormState;
  setInviteForm: (next: StaffInviteFormState) => void;
  submitting: boolean;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const StaffInviteModal: React.FC<StaffInviteModalProps> = ({
  isOpen,
  inviteForm,
  setInviteForm,
  submitting,
  onSubmit,
  onClose,
}) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-sm p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-t-[28px] sm:rounded-2xl max-w-lg w-full p-6 shadow-2xl relative max-h-[90vh] overflow-y-auto">
        <div className="w-12 h-1 bg-slate-300 dark:bg-slate-700 rounded-full mx-auto mb-4 block sm:hidden" />
        <button
          onClick={onClose}
          className="absolute right-4 top-4 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded-lg"
          aria-label="Close invite modal"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="flex items-center gap-3 mb-4">
          <div className="w-10 h-10 rounded-xl bg-brand-100 dark:bg-brand-950/60 text-brand-600 dark:text-brand-400 flex items-center justify-center shrink-0">
            <UserCheck className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-bold text-lg text-slate-900 dark:text-white">
              Add Store Employee
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Create secure staff credentials with role-based Kirana access permissions.
            </p>
          </div>
        </div>

        <form onSubmit={onSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Full Name (ಹೆಸರು) *
            </label>
            <input
              type="text"
              required
              placeholder="e.g. Ramesh Pujar"
              value={inviteForm.full_name}
              onChange={(e) => setInviteForm({ ...inviteForm, full_name: e.target.value })}
              className="w-full px-3 py-2 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Mobile Number (WhatsApp)
              </label>
              <input
                type="tel"
                placeholder="e.g. 9845012345"
                value={inviteForm.phone}
                onChange={(e) => setInviteForm({ ...inviteForm, phone: e.target.value })}
                className="w-full px-3 py-2 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
              />
              <p className="text-[10px] text-slate-400 mt-0.5">
                Used for 1-click WhatsApp credentials
              </p>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Email Address *
              </label>
              <input
                type="email"
                required
                placeholder="cashier@smartstock.in"
                value={inviteForm.email}
                onChange={(e) => setInviteForm({ ...inviteForm, email: e.target.value })}
                className="w-full px-3 py-2 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
              />
              <p className="text-[10px] text-slate-400 mt-0.5">
                Used to log into the SmartStock portal
              </p>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
              Select Role &amp; Capabilities *
            </label>
            <div className="grid grid-cols-2 gap-3">
              <div
                onClick={() => setInviteForm({ ...inviteForm, role: "CASHIER" })}
                className={`p-3.5 rounded-xl border cursor-pointer transition-all ${
                  inviteForm.role === "CASHIER"
                    ? "border-emerald-500 bg-emerald-50/50 dark:bg-emerald-950/30 ring-2 ring-emerald-500/20"
                    : "border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/60 hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center gap-2 mb-1.5">
                  <ShoppingBag
                    className={`w-4 h-4 ${
                      inviteForm.role === "CASHIER" ? "text-emerald-600" : "text-slate-400"
                    }`}
                  />
                  <span className="font-bold text-xs text-slate-900 dark:text-white">
                    Counter Cashier
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
                  POS billing and customer Khata ledger only.{" "}
                  <strong>Purchase costs &amp; margins are strictly hidden.</strong>
                </p>
              </div>

              <div
                onClick={() => setInviteForm({ ...inviteForm, role: "MANAGER" })}
                className={`p-3.5 rounded-xl border cursor-pointer transition-all ${
                  inviteForm.role === "MANAGER"
                    ? "border-blue-500 bg-blue-50/50 dark:bg-blue-950/30 ring-2 ring-blue-500/20"
                    : "border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/60 hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center gap-2 mb-1.5">
                  <ShieldCheck
                    className={`w-4 h-4 ${
                      inviteForm.role === "MANAGER" ? "text-blue-600" : "text-slate-400"
                    }`}
                  />
                  <span className="font-bold text-xs text-slate-900 dark:text-white">
                    Store Manager
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
                  Full inventory, purchase orders, receiving, and expenses. Cannot edit owner UPI or tax setup.
                </p>
              </div>
            </div>
          </div>

          <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 text-[11px] text-slate-600 dark:text-slate-300">
            The invited employee receives a single-use link to set their own secure password (or sign in with their existing SmartStock account) before gaining access.
          </div>

          <div className="flex justify-end gap-3 pt-3 border-t border-slate-200 dark:border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 border border-slate-300 dark:border-slate-700 rounded-lg text-xs font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-5 py-2 bg-brand-600 hover:bg-brand-700 text-white rounded-lg text-xs font-bold shadow-sm disabled:opacity-50 flex items-center gap-2"
            >
              {submitting ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  Creating Invite...
                </>
              ) : (
                <>
                  <Plus className="w-4 h-4" />
                  Send Invitation Link
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
