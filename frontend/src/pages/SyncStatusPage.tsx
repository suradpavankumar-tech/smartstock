import React, { useState, useEffect } from "react";
import { useOfflineSync } from "../context/OfflineSyncContext";
import { api } from "../services/api";
import { SyncStatusResponse } from "../types";
import { useLanguage } from "../context/LanguageContext";
import {
  Wifi,
  WifiOff,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  ShieldCheck,
  RotateCcw,
  Trash2,
} from "lucide-react";

export const SyncStatusPage: React.FC = () => {
  const { t } = useLanguage();
  const {
    isOnline,
    queue,
    failedItems,
    pendingCount,
    failedCount,
    lastSyncedAt,
    syncNow,
    retryFailedItem,
    discardFailedItem,
    isSyncing,
  } = useOfflineSync();

  const [serverHealth, setServerHealth] = useState<SyncStatusResponse | null>(null);
  const [checking, setChecking] = useState(false);
  const [syncNotice, setSyncNotice] = useState<string | null>(null);

  const checkServer = async () => {
    setChecking(true);
    try {
      const res = await api.getSyncStatus();
      setServerHealth(res);
    } catch {
      setServerHealth({ connection_status: "UNREACHABLE", status: "UNREACHABLE" });
    } finally {
      setChecking(false);
    }
  };

  useEffect(() => {
    checkServer();
  }, [isOnline]);

  const isServerHealthy =
    serverHealth?.connection_status === "ONLINE" ||
    serverHealth?.status === "healthy" ||
    serverHealth?.status === "ok";

  const handleManualSync = async () => {
    setSyncNotice(null);
    const res = await syncNow();
    if (res.processed > 0 || res.skipped > 0 || res.failed > 0) {
      const parts: string[] = [];
      if (res.processed > 0) parts.push(`${res.processed} synced`);
      if (res.skipped > 0) parts.push(`${res.skipped} already synced`);
      if (res.failed > 0) parts.push(`${res.failed} failed`);
      setSyncNotice(`Sync finished: ${parts.join(", ")}.`);
    }
    checkServer();
  };

  return (
    <div className="space-y-6 pb-2">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 text-emerald-400 flex items-center justify-center shrink-0">
            {isOnline ? (
              <Wifi className="w-4 h-4 text-emerald-400" />
            ) : (
              <WifiOff className="w-4 h-4 text-amber-400" />
            )}
          </div>
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
              {t("navSync")}
            </h1>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              Resilient local queue inspection, network heartbeat, and safe two-way server synchronization
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 self-start sm:self-auto">
          <button
            type="button"
            onClick={checkServer}
            disabled={checking}
            className="flex items-center gap-1.5 px-3 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 rounded-lg text-sm font-medium transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${checking ? "animate-spin" : ""}`} />
            Recheck
          </button>
          <button
            type="button"
            onClick={handleManualSync}
            disabled={!isOnline || isSyncing || pendingCount === 0}
            className="flex items-center gap-2 px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white rounded-lg text-sm font-medium transition-colors shadow-sm disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${isSyncing ? "animate-spin" : ""}`} />
            {isSyncing ? "Synchronizing..." : "Sync Pending Queue"}
          </button>
        </div>
      </div>

      {syncNotice && (
        <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300 text-xs font-medium">
          {syncNotice}
        </div>
      )}

      {/* Connectivity & Health Status Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 shadow-sm space-y-1">
          <div className="text-xs text-slate-500 dark:text-slate-400">
            Client Network State
          </div>
          <div className="text-lg font-bold flex items-center gap-2 text-slate-900 dark:text-white">
            {isOnline ? (
              <>
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse" />
                Connected (Online)
              </>
            ) : (
              <>
                <span className="w-2.5 h-2.5 rounded-full bg-amber-500" />
                Disconnected (Offline)
              </>
            )}
          </div>
          <div className="text-xs text-slate-400">
            {isOnline
              ? "Auto-retries every 30s if bills are queued"
              : "Local storage fallback engaged"}
          </div>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 shadow-sm space-y-1">
          <div className="text-xs text-slate-500 dark:text-slate-400">
            Pending Queue Length
          </div>
          <div className="text-2xl font-bold text-brand-600 dark:text-brand-400 flex items-baseline gap-2">
            <span>{pendingCount}</span>
            {failedCount > 0 && (
              <span className="text-xs font-semibold text-rose-500">
                ({failedCount} failed)
              </span>
            )}
          </div>
          <div className="text-xs text-slate-400">
            {lastSyncedAt
              ? `Last synced ${new Date(lastSyncedAt).toLocaleTimeString()}`
              : "Transactions buffered locally"}
          </div>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 shadow-sm space-y-1">
          <div className="text-xs text-slate-500 dark:text-slate-400">
            Server Sync Endpoint
          </div>
          <div className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-1.5 mt-1">
            {checking ? (
              <>
                <RefreshCw className="w-4 h-4 text-sky-400 animate-spin" />
                Checking Connectivity...
              </>
            ) : isServerHealthy ? (
              <>
                <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                Server Healthy (Online)
              </>
            ) : (
              <>
                <AlertTriangle className="w-4 h-4 text-amber-500" />
                Server Unreachable
              </>
            )}
          </div>
          <div className="text-xs text-slate-400">
            {serverHealth?.business_name
              ? `Connected to ${serverHealth.business_name}`
              : "FastAPI /api/v1/sync/push"}
          </div>
        </div>
      </div>

      {/* Rejected / Failed Items Requiring Attention */}
      {failedItems.length > 0 && (
        <div className="bg-rose-50/70 dark:bg-rose-950/25 border border-rose-200 dark:border-rose-800/60 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-rose-700 dark:text-rose-300">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>Failed Sync Items ({failedItems.length}) — Action Required</span>
            </div>
          </div>
          <div className="divide-y divide-rose-200/70 dark:divide-rose-800/40">
            {failedItems.map((item) => (
              <div
                key={item.client_uuid}
                className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
              >
                <div className="space-y-1 min-w-0">
                  <div className="font-semibold text-slate-900 dark:text-white flex items-center gap-2">
                    <span>{item.action_type}</span>
                    <span className="font-mono text-[11px] text-slate-500">
                      {item.client_uuid}
                    </span>
                  </div>
                  <div className="text-rose-700 dark:text-rose-300">
                    {item.error_message}
                  </div>
                  <div className="text-[11px] text-slate-500 font-mono">
                    Failed at {new Date(item.failed_at).toLocaleString()}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => void retryFailedItem(item.client_uuid)}
                    disabled={!isOnline || isSyncing}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-700 text-white font-semibold disabled:opacity-50"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    Retry
                  </button>
                  <button
                    type="button"
                    onClick={() => discardFailedItem(item.client_uuid)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-600/15 hover:bg-rose-600/25 text-rose-700 dark:text-rose-300 font-semibold"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    Discard
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Conflict Resolution Principle */}
      <div className="bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
          <ShieldCheck className="w-4 h-4 text-brand-600 dark:text-brand-400" />
          Deterministic Conflict Resolution Rules
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs text-slate-600 dark:text-slate-400 leading-relaxed">
          <div className="bg-white dark:bg-slate-900 p-3 rounded-lg border border-slate-200 dark:border-slate-800 space-y-1">
            <div className="font-semibold text-slate-800 dark:text-slate-200">
              1. Idempotency Key Guarantee
            </div>
            <p>
              Every billing transaction generated offline receives a unique client idempotency key. Even if retried multiple times on spotty network connections, duplicate charges and phantom stock deductions are impossible.
            </p>
          </div>

          <div className="bg-white dark:bg-slate-900 p-3 rounded-lg border border-slate-200 dark:border-slate-800 space-y-1">
            <div className="font-semibold text-slate-800 dark:text-slate-200">
              2. Server-Authoritative Ledger
            </div>
            <p>
              When queued offline sales sync with the backend, stock movements are appended to the immutable chronological ledger (`StockMovement`) and rejected bills are preserved above for manual retry instead of being silently dropped.
            </p>
          </div>
        </div>
      </div>

      {/* Buffered Transactions Queue Table */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden shadow-sm space-y-4 p-5">
        <h3 className="font-semibold text-slate-900 dark:text-white text-base">
          Local Storage Mutation Queue
        </h3>
        {queue.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400 border border-dashed border-slate-200 dark:border-slate-800 rounded-lg">
            Queue is empty. All counter sales and transactions have been synced to the database.
          </div>
        ) : (
          <>
            {/* Mobile Queue Cards (<md) */}
            <div className="block md:hidden divide-y divide-slate-100 dark:divide-slate-800 -mx-5 -mb-5">
              {queue.map((item, idx) => (
                <div key={item.client_uuid || idx} className="p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-xs text-slate-900 dark:text-white">{item.action_type}</span>
                    <span className="inline-flex px-2 py-0.5 rounded text-[10px] font-bold bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-400 border border-amber-200 dark:border-amber-800">
                      QUEUED
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-[11px] font-mono text-slate-500">
                    <span className="truncate max-w-[200px]" title={item.client_uuid}>Key: {item.client_uuid}</span>
                    <span>{new Date(item.created_at_client).toLocaleTimeString()}</span>
                  </div>
                </div>
              ))}
            </div>

            {/* Desktop Table View (>=md) */}
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/60 border-b border-slate-200 dark:border-slate-800 text-slate-500">
                  <tr>
                    <th className="py-2.5 px-4 font-semibold">Entity Type</th>
                    <th className="py-2.5 px-4 font-semibold">Action</th>
                    <th className="py-2.5 px-4 font-semibold">Idempotency Key</th>
                    <th className="py-2.5 px-4 font-semibold">Buffered At</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {queue.map((item, idx) => (
                    <tr key={item.client_uuid || idx} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/30">
                      <td className="py-3 px-4 font-medium text-slate-900 dark:text-white">
                        {item.action_type}
                      </td>
                      <td className="py-3 px-4 font-mono text-slate-600 dark:text-slate-400">
                        QUEUED
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-500">
                        {item.client_uuid}
                      </td>
                      <td className="py-3 px-4 text-slate-400 font-mono">
                        {new Date(item.created_at_client).toLocaleTimeString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
