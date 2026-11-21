import React from "react";
import { LucideIcon, ShieldCheck, Package } from "lucide-react";
import { useLanguage } from "../../context/LanguageContext";

export interface EmptyStateProps {
  icon?: LucideIcon;
  title: string;
  description?: string;
  actionText?: string;
  onAction?: () => void;
  secondaryActionText?: string;
  onSecondaryAction?: () => void;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  icon: Icon = Package,
  title,
  description,
  actionText,
  onAction,
  secondaryActionText,
  onSecondaryAction,
}) => {
  const { t } = useLanguage();

  return (
    <div className="liquid-glass rounded-xl p-8 sm:p-10 text-center max-w-lg mx-auto my-6 text-[#F8FAFC] border border-white/[0.08]">
      <div className="w-12 h-12 rounded-xl bg-white/[0.04] border border-white/10 text-[#6EE7B7] flex items-center justify-center mx-auto mb-3.5">
        <Icon className="w-6 h-6" />
      </div>

      <h3 className="text-sm sm:text-base font-bold text-[#F8FAFC] mb-1.5 tracking-tight">
        {title}
      </h3>

      <p className="text-xs text-[#A1AEBB] mb-5 leading-relaxed max-w-sm mx-auto">
        {description || t("zeroDataExplanation")}
      </p>

      <div className="flex items-center justify-center gap-2.5 flex-wrap">
        {actionText && onAction && (
          <button
            onClick={onAction}
            className="px-4 py-2 rounded-lg liquid-btn-primary font-semibold text-xs transition-all active:scale-[0.98]"
          >
            {actionText}
          </button>
        )}
        {secondaryActionText && onSecondaryAction && (
          <button
            onClick={onSecondaryAction}
            className="px-4 py-2 rounded-lg liquid-btn-secondary font-medium text-xs transition-all active:scale-[0.98]"
          >
            {secondaryActionText}
          </button>
        )}
      </div>
    </div>
  );
};
