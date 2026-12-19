import React from "react";
import { Database, Sparkles, Sliders, ExternalLink } from "lucide-react";
import { AISourceChip } from "../../types";
import { NavItemKey } from "../../components/Sidebar";

interface SourceChipsBarProps {
  chips?: AISourceChip[];
  onNavigateTab?: (tab: NavItemKey) => void;
}

export const SourceChipsBar: React.FC<SourceChipsBarProps> = ({
  chips,
  onNavigateTab,
}) => {
  if (!chips || chips.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-1.5 pt-2">
      <span className="text-[10px] uppercase tracking-wider font-semibold text-slate-500 mr-0.5">
        Sources:
      </span>
      {chips.map((chip, idx) => {
        const isForecast = chip.data_type === "FORECAST";
        const isSim = chip.data_type === "HYPOTHETICAL_SIMULATION";
        const styleClass = isSim
          ? "bg-amber-500/10 border-amber-500/30 text-amber-300 hover:bg-amber-500/20"
          : isForecast
          ? "bg-sky-500/10 border-sky-500/30 text-sky-300 hover:bg-sky-500/20"
          : "bg-emerald-500/10 border-emerald-500/30 text-emerald-300 hover:bg-emerald-500/20";

        const Icon = isSim ? Sliders : isForecast ? Sparkles : Database;
        const canNavigate = Boolean(onNavigateTab && chip.target_tab);

        return (
          <button
            key={`${chip.label}-${idx}`}
            type="button"
            disabled={!canNavigate}
            onClick={() => {
              if (onNavigateTab && chip.target_tab) {
                onNavigateTab(chip.target_tab as NavItemKey);
              }
            }}
            title={chip.detail || chip.label}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-medium transition-colors ${styleClass} ${
              canNavigate ? "cursor-pointer" : "cursor-default"
            }`}
          >
            <Icon className="w-3 h-3 shrink-0" />
            <span>{chip.label}</span>
            {canNavigate && <ExternalLink className="w-2.5 h-2.5 opacity-60" />}
          </button>
        );
      })}
    </div>
  );
};
