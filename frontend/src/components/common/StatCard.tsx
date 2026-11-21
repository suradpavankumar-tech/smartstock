import React from "react";
import { LucideIcon, Info } from "lucide-react";

export interface StatCardProps {
  label?: string;
  title?: string;
  value: string | number;
  subtitle?: string;
  icon: LucideIcon | React.ReactNode;
  definition?: string;
  trend?: {
    value: string;
    isPositive: boolean;
  };
  color?: "emerald" | "blue" | "amber" | "violet" | "slate";
}

export const StatCard: React.FC<StatCardProps> = ({
  label,
  title,
  value,
  subtitle,
  icon,
  definition,
  trend,
  color = "emerald",
}) => {
  const displayTitle = label || title || "Metric";
  const colorStyles = {
    emerald: "bg-[#6EE7B7]/10 text-[#6EE7B7] border-[#6EE7B7]/25",
    blue: "bg-[#7DD3FC]/10 text-[#7DD3FC] border-[#7DD3FC]/25",
    amber: "bg-[#FBBF24]/10 text-[#FBBF24] border-[#FBBF24]/25",
    violet: "bg-[#A78BFA]/10 text-[#A78BFA] border-[#A78BFA]/25",
    slate: "bg-white/[0.04] text-[#A1AEBB] border-white/10",
  };

  const renderIcon = () => {
    if (React.isValidElement(icon)) {
      return icon;
    }
    if (typeof icon === "function") {
      const IconComponent = icon as LucideIcon;
      return <IconComponent className="w-4 h-4" />;
    }
    return null;
  };

  return (
    <div className="liquid-glass-interactive p-4 sm:p-5 rounded-xl relative group border border-white/[0.09]">
      <div className="flex items-center justify-between mb-2.5">
        <div className="text-xs font-medium text-[#A1AEBB] flex items-center gap-1.5">
          <span>{displayTitle}</span>
          {definition && (
            <div className="relative group/tooltip inline-block">
              <Info className="w-3.5 h-3.5 text-[#A1AEBB] hover:text-[#F8FAFC] cursor-help" />
              <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 hidden group-hover/tooltip:block z-50 w-60 p-2.5 liquid-modal text-[#F8FAFC] text-[11px] rounded-lg border border-white/15 pointer-events-none shadow-xl">
                {definition}
              </div>
            </div>
          )}
        </div>
        <div className={`w-8 h-8 rounded-lg flex items-center justify-center border ${colorStyles[color]}`}>
          {renderIcon()}
        </div>
      </div>

      <div className="text-2xl font-bold text-[#F8FAFC] tracking-tight tabular-nums mb-1">
        {value}
      </div>

      <div className="flex items-center justify-between text-[11.5px] text-[#A1AEBB]">
        <span>{subtitle || "Current cycle"}</span>
        {trend && (
          <span className={`font-semibold tabular-nums ${trend.isPositive ? "text-[#6EE7B7]" : "text-[#FB7185]"}`}>
            {trend.value}
          </span>
        )}
      </div>
    </div>
  );
};
