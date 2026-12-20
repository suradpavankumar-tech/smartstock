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
  ChevronDown,
  AlertCircle,
  RefreshCw,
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
    enTitle: "Festival Rush",
    knTitle: "ಹಬ್ಬದ ರಶ್",
    enSub: "+35% sales · +2d delay",
    knSub: "+35% ಮಾರಾಟ · +2 ದಿನ ವಿಳಂಬ",
    icon: <Sparkles className="w-3.5 h-3.5 text-[#FBBF24]" />,
    demand: 35,
    price: 0,
    delay: 2,
    khata: 0,
    horizon: 30,
  },
  {
    id: "discount_10",
    enTitle: "10% Discount",
    knTitle: "10% ಡಿಸ್ಕೌಂಟ್",
    enSub: "Check if profit grows",
    knSub: "ಲಾಭ ಹೆಚ್ಚಾಗುತ್ತದೆಯೇ ನೋಡಿ",
    icon: <Tag className="w-3.5 h-3.5 text-[#6EE7B7]" />,
    demand: 0,
    price: -10,
    delay: 0,
    khata: 0,
    horizon: 30,
  },
  {
    id: "supplier_delay",
    enTitle: "Supplier 5d Late",
    knTitle: "ವಿತರಕ 5 ದಿನ ತಡ",
    enSub: "Which shelves empty first",
    knSub: "ಯಾವ ವಸ್ತು ಖಾಲಿಯಾಗುತ್ತದೆ",
    icon: <Truck className="w-3.5 h-3.5 text-[#FB7185]" />,
    demand: 0,
    price: 0,
    delay: 5,
    khata: 0,
    horizon: 14,
  },
  {
    id: "slow_month",
    enTitle: "Slow Month",
    knTitle: "ಮಂದ ಮಾರಾಟ",
    enSub: "-25% sales · expiry check",
    knSub: "-25% ಮಾರಾಟ · ಅವಧಿ ಪರಿಶೀಲನೆ",
    icon: <CloudRain className="w-3.5 h-3.5 text-[#7DD3FC]" />,
    demand: -25,
    price: 0,
    delay: 0,
    khata: 5,
    horizon: 30,
  },
  {
    id: "khata_late",
    enTitle: "Khata Late",
    knTitle: "ಖಾತಾ ತಡವಾದರೆ",
    enSub: "+15d credit cash check",
    knSub: "+15 ದಿನ ಸಾಲ ವಸೂಲಿ ವಿಳಂಬ",
    icon: <CreditCard className="w-3.5 h-3.5 text-[#A78BFA]" />,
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
  const [showCustomSliders, setShowCustomSliders] = useState<boolean>(false);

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
    <div className="max-w-7xl mx-auto pb-2">
      <div className="rounded-2xl bg-[#0D121D]/90 border border-white/[0.08] shadow-sm relative overflow-hidden backdrop-blur-xl">
        {/* 1. Header & Horizon Underline Tabs */}
        <div className="relative z-10 flex flex-col lg:flex-row lg:items-center justify-between gap-4 px-5 sm:px-7 py-4 border-b border-white/[0.08]">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 text-[#A78BFA] flex items-center justify-center shrink-0">
              <Sliders className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-mono text-[#6EE7B7] tracking-wider uppercase font-semibold">
                  {t("navSimulator")}
                </span>
                <span className="text-[10.5px] font-mono px-2 py-0.5 rounded-md bg-white/[0.05] border border-white/[0.1] text-[#A1AEBB]">
                  {isKn ? "ಸುರಕ್ಷಿತ ಪರೀಕ್ಷೆ" : "Safe Sandbox"}
                </span>
              </div>
              <p className="text-[11.5px] text-[#A1AEBB] mt-0.5">
                {isKn
                  ? "ನಿಜವಾದ ಸ್ಟಾಕ್ ಬದಲಾಯಿಸದೆ ಡಿಸ್ಕೌಂಟ್, ಹಬ್ಬದ ರಶ್, ವಿತರಕ ವಿಳಂಬ ಮತ್ತು ಖಾತಾ ಪರೀಕ್ಷಿಸಿ"
                  : "Test discounts, festival rushes, supplier delays & Khata cash flow safely — never changes live data"}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between lg:justify-end gap-4 shrink-0">
            {/* Underline Horizon Tabs */}
            <div className="flex items-center gap-4 text-xs font-semibold">
              {([7, 14, 30] as const).map((h) => {
                const isActive = horizon === h;
                return (
                  <button
                    key={h}
                    type="button"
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
                    className={`pb-1.5 relative transition-all whitespace-nowrap ${
                      isActive ? "text-[#F8FAFC] font-bold" : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                    }`}
                  >
                    {isKn ? `${h} ದಿನ` : `${h} Days`}
                    {isActive && (
                      <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#6EE7B7] rounded-full" />
                    )}
                  </button>
                );
              })}
            </div>

            <button
              type="button"
              onClick={() => setShowCustomSliders((prev) => !prev)}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold border flex items-center gap-1.5 transition-all whitespace-nowrap ${
                showCustomSliders || activePreset === "custom"
                  ? "bg-[#5EEAD4]/15 border-[#5EEAD4]/40 text-[#6EE7B7]"
                  : "bg-white/[0.03] border-white/[0.1] text-[#A1AEBB] hover:text-[#F8FAFC]"
              }`}
            >
              <Sliders className="w-3.5 h-3.5" />
              <span>{isKn ? "ಕಸ್ಟಮ್ ಸ್ಲೈಡರ್" : "Customize Sliders"}</span>
              <ChevronDown
                className={`w-3.5 h-3.5 transition-transform ${
                  showCustomSliders ? "rotate-180" : ""
                }`}
              />
            </button>
          </div>
        </div>

        {/* 2. Compact 1-Click Shopkeeper Presets */}
        <div className="relative z-10 px-5 sm:px-7 py-3.5 border-b border-white/[0.08] bg-[#080B10]/25">
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5">
            {PRESETS.map((p) => {
              const isSelected = activePreset === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => handleSelectPreset(p)}
                  className={`text-left rounded-xl px-3.5 py-2.5 border transition-all ${
                    isSelected
                      ? "bg-[#5EEAD4]/12 border-[#5EEAD4]/45 shadow-sm"
                      : "bg-white/[0.02] border-white/[0.08] hover:border-white/[0.18] hover:bg-white/[0.04]"
                  }`}
                >
                  <div className="flex items-center gap-1.5 mb-1">
                    {p.icon}
                    <span className="text-xs font-bold text-[#F8FAFC] truncate">
                      {isKn ? p.knTitle : p.enTitle}
                    </span>
                  </div>
                  <div className="text-[10.5px] text-[#A1AEBB] leading-snug truncate">
                    {isKn ? p.knSub : p.enSub}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Collapsible 4-Slider Custom Tweak Drawer */}
          {showCustomSliders && (
            <div className="mt-3.5 pt-3.5 border-t border-white/[0.08] space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
                {/* Slider 1: Sales Change */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[#CBD5E1]">
                      {isKn ? "ಮಾರಾಟ ಬದಲಾವಣೆ" : "Sales Change"}
                    </span>
                    <span className="font-mono font-bold text-[#7DD3FC] tabular-nums">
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
                    className="w-full accent-[#5EEAD4]"
                  />
                  <div className="flex justify-between text-[10px] text-[#A1AEBB]/75">
                    <span>-60% {isKn ? "ಮಂದ" : "Slow"}</span>
                    <span>{isKn ? "ಸಾಮಾನ್ಯ" : "Normal"}</span>
                    <span>+100% {isKn ? "ರಶ್" : "Rush"}</span>
                  </div>
                </div>

                {/* Slider 2: Discount / Price */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[#CBD5E1]">
                      {isKn ? "ಬೆಲೆ / ಡಿಸ್ಕೌಂಟ್" : "Price / Discount"}
                    </span>
                    <span className="font-mono font-bold text-[#6EE7B7] tabular-nums">
                      {pricePct === 0
                        ? isKn
                          ? "ಬದಲಾವಣೆ ಇಲ್ಲ"
                          : "No change"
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
                    className="w-full accent-[#6EE7B7]"
                  />
                  <div className="flex justify-between text-[10px] text-[#A1AEBB]/75">
                    <span>25% Off</span>
                    <span>0%</span>
                    <span>+20%</span>
                  </div>
                </div>

                {/* Slider 3: Supplier Delay */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[#CBD5E1]">
                      {isKn ? "ವಿತರಕ ವಿಳಂಬ" : "Supplier Delay"}
                    </span>
                    <span className="font-mono font-bold text-[#FB7185] tabular-nums">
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
                    className="w-full accent-[#FB7185]"
                  />
                  <div className="flex justify-between text-[10px] text-[#A1AEBB]/75">
                    <span>{isKn ? "ಸಮಯಕ್ಕೆ" : "On time"}</span>
                    <span>+7d</span>
                    <span>+15d</span>
                  </div>
                </div>

                {/* Slider 4: Khata Delay */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[#CBD5E1]">
                      {isKn ? "ಖಾತಾ ಪಾವತಿ ವಿಳಂಬ" : "Khata Delay"}
                    </span>
                    <span className="font-mono font-bold text-[#A78BFA] tabular-nums">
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
                    className="w-full accent-[#A78BFA]"
                  />
                  <div className="flex justify-between text-[10px] text-[#A1AEBB]/75">
                    <span>{isKn ? "ಸಾಮಾನ್ಯ" : "Normal"}</span>
                    <span>+15d</span>
                    <span>+30d</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-white/[0.08]">
                <button
                  type="button"
                  onClick={handleReset}
                  className="liquid-btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-[#A1AEBB] hover:text-[#F8FAFC]"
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
                  className="liquid-btn-primary inline-flex items-center gap-1.5 px-4 py-1.5 rounded-xl text-xs font-bold disabled:opacity-60"
                >
                  <Play className="w-3.5 h-3.5" />
                  <span>
                    {loading
                      ? isKn
                        ? "ಲೆಕ್ಕಾಚಾರ..."
                        : "Simulating..."
                      : isKn
                      ? "ಪರೀಕ್ಷೆ ನಡೆಸಿ"
                      : "Run Scenario"}
                  </span>
                </button>
              </div>
            </div>
          )}
        </div>

        {/* 3. Results Area */}
        <div className="relative z-10">
          {error ? (
            <div className="m-5 sm:m-7 p-4 rounded-xl bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{error}</span>
              </div>
              <button
                type="button"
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
                className="underline font-semibold hover:text-[#F8FAFC]"
              >
                {isKn ? "ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ" : "Retry"}
              </button>
            </div>
          ) : loading && !result ? (
            <div className="py-16 text-center text-xs text-[#A1AEBB] space-y-2.5">
              <RefreshCw className="w-5 h-5 animate-spin mx-auto text-[#5EEAD4]" />
              <div>
                {isKn
                  ? "500 ಅಂಗಡಿ ಸನ್ನಿವೇಶಗಳನ್ನು ಪರೀಕ್ಷಿಸಲಾಗುತ್ತಿದೆ..."
                  : "Running 500 realistic shop scenarios..."}
              </div>
            </div>
          ) : result ? (
            <div className={loading ? "opacity-65 transition-opacity" : ""}>
              <SimulatorOutcomePanel
                result={result}
                isKn={isKn}
                onNavigateTab={onNavigateTab}
              />
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
