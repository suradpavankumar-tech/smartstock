import React from "react";
import { Check, CheckCircle2, Copy, MessageCircle, X } from "lucide-react";
import { Role } from "../../types";

export interface StaffCredentialCard {
  mode: "INVITE" | "RESET";
  full_name: string;
  email: string;
  phone?: string;
  role: Role;
  secret: string;
  inviteUrl?: string;
  expiresAt?: string;
}

interface StaffCredentialCardModalProps {
  card: StaffCredentialCard | null;
  businessName: string;
  copiedCredentials: boolean;
  getShareText: (card: StaffCredentialCard) => string;
  onCopy: (text: string) => void;
  onWhatsAppShare: (phone: string | undefined, text: string) => void;
  onClose: () => void;
}

export const StaffCredentialCardModal: React.FC<StaffCredentialCardModalProps> = ({
  card,
  businessName,
  copiedCredentials,
  getShareText,
  onCopy,
  onWhatsAppShare,
  onClose,
}) => {
  if (!card) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-sm p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4">
      <div className="bg-white dark:bg-slate-900 border border-emerald-300 dark:border-emerald-800/80 rounded-t-[28px] sm:rounded-2xl max-w-md w-full p-6 shadow-2xl relative max-h-[90vh] overflow-y-auto">
        <div className="w-12 h-1 bg-slate-300 dark:bg-slate-700 rounded-full mx-auto mb-4 block sm:hidden" />
        <button
          onClick={onClose}
          className="absolute right-4 top-4 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
          aria-label="Close credential modal"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="text-center mb-4">
          <div className="w-12 h-12 rounded-full bg-emerald-100 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400 flex items-center justify-center mx-auto mb-2">
            <CheckCircle2 className="w-6 h-6" />
          </div>
          <h3 className="font-bold text-lg text-slate-900 dark:text-white">
            {card.mode === "INVITE" ? "Invitation Link Ready!" : "Password Reset Complete"}
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {card.mode === "INVITE"
              ? "Share this single-use acceptance link directly with the staff member."
              : "Share the updated password securely with the staff member. Old sessions are logged out."}
          </p>
        </div>

        <div className="bg-slate-50 dark:bg-slate-800/70 border border-dashed border-slate-300 dark:border-slate-700 rounded-xl p-4 space-y-2.5 font-mono text-xs text-slate-800 dark:text-slate-200">
          <div className="flex justify-between items-center border-b border-slate-200 dark:border-slate-700 pb-2">
            <span className="text-slate-400 uppercase text-[10px]">Shop Name:</span>
            <span className="font-bold">{businessName}</span>
          </div>
          <div className="flex justify-between items-center">
            <span className="text-slate-400">Staff Name:</span>
            <span className="font-semibold">{card.full_name}</span>
          </div>
          <div className="flex justify-between items-center">
            <span className="text-slate-400">Assigned Role:</span>
            <span className="font-bold text-brand-600 dark:text-brand-400">{card.role}</span>
          </div>
          <div className="flex justify-between items-center">
            <span className="text-slate-400">Email:</span>
            <span className="font-bold">{card.email}</span>
          </div>
          {card.mode === "INVITE" ? (
            <div className="bg-emerald-50 dark:bg-emerald-950/40 p-2.5 rounded border border-emerald-200 dark:border-emerald-900/60 space-y-1">
              <div className="text-emerald-800 dark:text-emerald-300 font-semibold text-[11px]">
                Invitation Link (Expires in 72h):
              </div>
              <div className="text-[11px] break-all text-emerald-950 dark:text-emerald-100 select-all">
                {card.inviteUrl}
              </div>
            </div>
          ) : (
            <div className="flex justify-between items-center bg-amber-50 dark:bg-amber-950/40 p-2 rounded border border-amber-200 dark:border-amber-900/60">
              <span className="text-amber-800 dark:text-amber-300 font-semibold">
                New Password:
              </span>
              <span className="font-extrabold text-base text-amber-900 dark:text-amber-200 tracking-wider">
                {card.secret}
              </span>
            </div>
          )}
          <div className="flex justify-between items-center text-[10px] text-slate-400 pt-1">
            <span>Portal URL:</span>
            <span>{window.location.origin}</span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 mt-5">
          <button
            onClick={() => onCopy(getShareText(card))}
            className="flex items-center justify-center gap-1.5 px-3 py-2.5 border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300 rounded-xl text-xs font-semibold transition-colors"
          >
            {copiedCredentials ? (
              <>
                <Check className="w-4 h-4 text-emerald-600" />
                Copied!
              </>
            ) : (
              <>
                <Copy className="w-4 h-4" />
                Copy Login Card
              </>
            )}
          </button>

          <button
            onClick={() => onWhatsAppShare(card.phone, getShareText(card))}
            className="flex items-center justify-center gap-1.5 px-3 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold transition-colors shadow-sm"
          >
            <MessageCircle className="w-4 h-4" />
            Send on WhatsApp
          </button>
        </div>

        <button
          onClick={onClose}
          className="w-full mt-3 py-2 text-center text-xs text-slate-500 hover:text-slate-700 dark:hover:text-slate-300"
        >
          Done &amp; Close
        </button>
      </div>
    </div>
  );
};
