import React, { useState, useEffect, useCallback } from "react";
import { UnifiedSimulationResult } from "../types";
import { api } from "../services/api";
import { useLanguage } from "../context/LanguageContext";
import { getErrorMessage } from "../utils/errors";
import { SimulatorOutcomePanel } from "../features/simulator/SimulatorOutcomePanel";
import {
  Sparkles,
  Tag,
  Truck,
  CloudRain,
  CreditCard,
  Sliders,
  Play,
  RotateCcw,
} from "lucide-react";

interface SimulatorPageProps {
  onNavigateTab?: (tab: string) => void;
}

interface ScenarioPreset {
  id: string;
  enTitle: string;
  knTitle: string;
  enSub: string;
  knSub: string;
  icon: React.ReactNode;
  demand: number;
  price: number;
  delay: number;
  khata: number;
  horizon: 7 | 14 | 30;
}

const PRESETS: ScenarioPreset[] = [
  {
    id: "festival_rush",
    enTitle: "Diwali / Festival Rush",
    knTitle: "ಹಬ್ಬದ ರಶ್",
    enSub: "+35% sales · +2d supplier delay",
    knSub: "+35% ಮಾರಾಟ · +2 ದಿನ ವಿಳಂಬ",
    icon: <Sparkles className="w-4 h-4 text-amber-500" />,
    demand: 35,
    price: 0,
    delay: 2,
    khata: 0,
    horizon: 30,
  },
  {
    id: "discount_10",
    enTitle: "10% Discount Sale",
    knTitle: "10% ಡಿಸ್ಕೌಂಟ್ ಸೇಲ್",
    enSub: "Checks if profit actually grows",
    knSub: "ಲಾಭ ಹೆಚ್ಚಾಗುತ್ತದೆಯೇ ನೋಡಿ",
    icon: <Tag className="w-4 h-4 text-emerald-500" />,
    demand: 0,
    price: -10,
    delay: 0,
    khata: 0,
    horizon: 30,
  },
  {
    id: "supplier_delay",
    enTitle: "Supplier Delayed 5d",
    knTitle: "ಸಪ್ಲೈಯರ್ 5 ದಿನ ತಡ",
    enSub: "See which shelves empty first",
    knSub: "ಯಾವ ವಸ್ತು ಖಾಲಿಯಾಗುತ್ತದೆ ನೋಡಿ",
    icon: <Truck className="w-4 h-4 text-rose-500" />,
    demand: 0,
    price: 0,
    delay: 5,
    khata: 0,
    horizon: 14,
  },
  {
    id: "slow_month",
    enTitle: "Slow / Rainy Month",
    knTitle: "ಮಂದ ಮಾರಾಟ / ಮಳೆಗಾಲ",
    enSub: "-25% sales · expiry & cash check",
    knSub: "-25% ಮಾರಾಟ · ಅವಧಿ ಮತ್ತು ನಗದು",
    icon: <CloudRain className="w-4 h-4 text-sky-500" />,
    demand: -25,
    price: 0,
    delay: 0,
    khata: 5,
    horizon: 30,
  },
  {
    id: "khata_late",
    enTitle: "Khata Paying Late",
    knTitle: "ಖಾತಾ ಹಣ ತಡವಾದರೆ",
    enSub: "+15d credit delay cash check",
    knSub: "+15 ದಿನ ಸಾಲ ವಸೂಲಿ ವಿಳಂಬ",
    icon: <CreditCard className="w-4 h-4 text-purple-500" />,
    demand: 10,
    price: 0,
    delay: 0,
    khata: 15,
    horizon: 30,
  },
];

export const SimulatorPage: React.FC<SimulatorPageProps> = ({ onNavigateTab }) => {
  const { t, language } = useLanguage();
  const isKn = language === "kn";

  const [activePreset, setActivePreset] = useState<string>("festival_rush");
  const [horizon, setHorizon] = useState<7 | 14 | 30>(30);
  const [demandPct, setDemandPct] = useState<number>(35);
  const [pricePct, setPricePct] = useState<number>(0);
  const [supplierDelay, setSupplierDelay] = useState<number>(2);
  const [khataDelay, setKhataDelay] = useState<number>(0);

  const [result, setResult] = useState<UnifiedSimulationResult | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const runSim = useCallback(
    async (params: {
      presetId: string | null;
      horizonDays: number;
      demand: number;
      price: number;
      delay: number;
      khata: number;
    }) => {
      setLoading(true);
      setError(null);
      try {
        const data = await api.runUnifiedSimulation({
          preset_id: params.presetId,
          horizon_days: params.horizonDays,
          demand_change_percent: params.demand,
          price_change_percent: params.price,
          supplier_delay_days: params.delay,
          khata_delay_days: params.khata,
          trials: 500,
        });
        setResult(data);
      } catch (err: unknown) {
        setError(getErrorMessage(err, "Failed to run What-If simulation"));
      } finally {
        setLoading(false);
      }
    },
    []
  );

  // Initial run on mount
  useEffect(() => {
    runSim({
      presetId: "festival_rush",
      horizonDays: 30,
      demand: 35,
      price: 0,
      delay: 2,
      khata: 0,
    });
  }, [runSim]);

  const handleSelectPreset = (p: ScenarioPreset) => {
    setActivePreset(p.id);
    setHorizon(p.horizon);
    setDemandPct(p.demand);
    setPricePct(p.price);
    setSupplierDelay(p.delay);
    setKhataDelay(p.khata);
    runSim({
      presetId: p.id,
      horizonDays: p.horizon,
      demand: p.demand,
      price: p.price,
      delay: p.delay,
      khata: p.khata,
    });
  };

  const handleReset = () => {
    setActivePreset("custom");
    setHorizon(30);
    setDemandPct(0);
    setPricePct(0);
    setSupplierDelay(0);
    setKhataDelay(0);
    runSim({
      presetId: "baseline",
      horizonDays: 30,
      demand: 0,
      price: 0,
      delay: 0,
      khata: 0,
    });
  };

  return (
    <div className="space-y-5 pb-4">
      {/* Clean Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500/20 to-emerald-500/20 border border-indigo-500/30 text-indigo-600 dark:text-indigo-400 flex items-center justify-center shrink-0">
            <Sliders className="w-4.5 h-4.5" />
          </div>
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
              {t("navSimulator")}
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {isKn
                ? "ನಿಮ್ಮ ಅಂಗಡಿಯ ನಿಜವಾದ ಡೇಟಾ ಬದಲಾಯಿಸದೆ, ಮುಂದೆ ಏನಾಗಬಹುದು ಎಂದು ಮೊದಲೇ ಪರೀಕ್ಷಿಸಿ"
                : "Test discounts, festival rushes, supplier delays & Khata cash flow safely — never touches live data"}
            </p>
          </div>
        </div>

        {/* Horizon Pills */}
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-medium self-start sm:self-center">
          {([7, 14, 30] as const).map((h) => (
            <button
              key={h}
              onClick={() => {
                setHorizon(h);
                runSim({
                  presetId: activePreset,
                  horizonDays: h,
                  demand: demandPct,
                  price: pricePct,
                  delay: supplierDelay,
                  khata: khataDelay,
                });
              }}
              className={`px-3 py-1 rounded-lg transition-all ${
                horizon === h
                  ? "bg-white dark:bg-slate-900 text-brand-600 dark:text-brand-400 shadow-sm font-bold"
                  : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
              }`}
            >
              {isKn ? `${h} ದಿನ` : `${h} Days`}
            </button>
          ))}
        </div>
      </div>

      {/* 1-Click Realistic Shopkeeper Presets */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5">
        {PRESETS.map((p) => {
          const isSelected = activePreset === p.id;
          return (
            <button
              key={p.id}
              type="button"
              onClick={() => handleSelectPreset(p)}
              className={`text-left rounded-2xl p-3.5 border transition-all ${
                isSelected
                  ? "bg-brand-50/70 dark:bg-brand-950/40 border-brand-500 ring-2 ring-brand-500/20 shadow-sm"
                  : "bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700"
              }`}
            >
              <div className="flex items-center gap-2 mb-1.5">
                {p.icon}
                <span className="text-xs font-bold text-slate-900 dark:text-white truncate">
                  {isKn ? p.knTitle : p.enTitle}
                </span>
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
                {isKn ? p.knSub : p.enSub}
              </div>
            </button>
          );
        })}
      </div>

      {/* Simple 4-Slider Custom Tweak Bar */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 space-y-4 shadow-sm">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {/* Slider 1: Sales Change */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-700 dark:text-slate-200">
                {isKn ? "ಮಾರಾಟ ಬದಲಾವಣೆ" : "Sales Change"}
              </span>
              <span className="font-mono font-bold text-brand-600 dark:text-brand-400">
                {demandPct >= 0 ? `+${demandPct}%` : `${demandPct}%`}
              </span>
            </div>
            <input
              type="range"
              min={-60}
              max={100}
              step={5}
              value={demandPct}
              onChange={(e) => {
                setActivePreset("custom");
                setDemandPct(Number(e.target.value));
              }}
              className="w-full accent-brand-600"
            />
            <div className="flex justify-between text-[10px] text-slate-400">
              <span>-60% Slow</span>
              <span>Normal</span>
              <span>+100% Rush</span>
            </div>
          </div>

          {/* Slider 2: Discount / Price */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-700 dark:text-slate-200">
                {isKn ? "ಬೆಲೆ / ಡಿಸ್ಕೌಂಟ್" : "Price / Discount"}
              </span>
              <span className="font-mono font-bold text-emerald-600 dark:text-emerald-400">
                {pricePct === 0
                  ? "No change"
                  : pricePct < 0
                  ? `${Math.abs(pricePct)}% OFF`
                  : `+${pricePct}%`}
              </span>
            </div>
            <input
              type="range"
              min={-25}
              max={20}
              step={1}
              value={pricePct}
              onChange={(e) => {
                setActivePreset("custom");
                setPricePct(Number(e.target.value));
              }}
              className="w-full accent-emerald-600"
            />
            <div className="flex justify-between text-[10px] text-slate-400">
              <span>25% Off</span>
              <span>0%</span>
              <span>+20% Price</span>
            </div>
          </div>

          {/* Slider 3: Supplier Delay */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-700 dark:text-slate-200">
                {isKn ? "ಸಪ್ಲೈಯರ್ ವಿಳಂಬ" : "Supplier Delay"}
              </span>
              <span className="font-mono font-bold text-rose-600 dark:text-rose-400">
                +{supplierDelay} {isKn ? "ದಿನ" : "days"}
              </span>
            </div>
            <input
              type="range"
              min={0}
              max={15}
              step={1}
              value={supplierDelay}
              onChange={(e) => {
                setActivePreset("custom");
                setSupplierDelay(Number(e.target.value));
              }}
              className="w-full accent-rose-600"
            />
            <div className="flex justify-between text-[10px] text-slate-400">
              <span>On time</span>
              <span>+7d</span>
              <span>+15d</span>
            </div>
          </div>

          {/* Slider 4: Khata Delay */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-700 dark:text-slate-200">
                {isKn ? "ಖಾತಾ ಪಾವತಿ ವಿಳಂಬ" : "Khata Payment Delay"}
              </span>
              <span className="font-mono font-bold text-purple-600 dark:text-purple-400">
                +{khataDelay} {isKn ? "ದಿನ" : "days"}
              </span>
            </div>
            <input
              type="range"
              min={0}
              max={30}
              step={5}
              value={khataDelay}
              onChange={(e) => {
                setActivePreset("custom");
                setKhataDelay(Number(e.target.value));
              }}
              className="w-full accent-purple-600"
            />
            <div className="flex justify-between text-[10px] text-slate-400">
              <span>Normal</span>
              <span>+15d</span>
              <span>+30d</span>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>{isKn ? "ರೀಸೆಟ್" : "Reset"}</span>
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() =>
              runSim({
                presetId: activePreset,
                horizonDays: horizon,
                demand: demandPct,
                price: pricePct,
                delay: supplierDelay,
                khata: khataDelay,
              })
            }
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 disabled:opacity-60 text-white text-xs font-bold shadow-sm transition-colors"
          >
            <Play className="w-3.5 h-3.5" />
            <span>{loading ? (isKn ? "ಲೆಕ್ಕಾಚಾರ..." : "Simulating...") : isKn ? "ಪರೀಕ್ಷೆ ನಡೆಸಿ" : "Run Scenario"}</span>
          </button>
        </div>
      </div>

      {/* Results Area */}
      {error ? (
        <div className="p-4 rounded-xl bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-900 text-rose-700 dark:text-rose-300 text-sm">
          {error}
        </div>
      ) : loading && !result ? (
        <div className="p-12 text-center text-sm text-slate-500 animate-pulse">
          Running 500 realistic shop scenarios...
        </div>
      ) : result ? (
        <SimulatorOutcomePanel result={result} isKn={isKn} onNavigateTab={onNavigateTab} />
      ) : null}
    </div>
  );
};
