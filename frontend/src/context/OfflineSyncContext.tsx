import React, { createContext, useContext, useState, useEffect } from "react";
import { api } from "../services/api";
import { useAuth } from "./AuthContext";

export interface QueueItem {
  client_uuid: string;
  action_type: string;
  payload: any;
  created_at_client: string;
}

interface OfflineSyncContextType {
  isOnline: boolean;
  pendingCount: number;
  queue: QueueItem[];
  enqueueAction: (action_type: string, payload: any) => Promise<string>;
  triggerSync: () => Promise<{ processed: number; skipped: number; failed: number }>;
  syncNow: () => Promise<any>;
  isSyncing: boolean;
}

const OfflineSyncContext = createContext<OfflineSyncContextType>({
  isOnline: true,
  pendingCount: 0,
  queue: [],
  enqueueAction: async () => "",
  triggerSync: async () => ({ processed: 0, skipped: 0, failed: 0 }),
  syncNow: async () => ({ processed: 0, skipped: 0, failed: 0 }),
  isSyncing: false,
});

const getQueueStorageKey = (businessId?: number | null): string | null =>
  businessId ? `smartstock_offline_queue_biz_${businessId}` : null;

export const OfflineSyncProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { currentBusiness, isAuthenticated } = useAuth();
  const activeBusinessId = isAuthenticated ? currentBusiness?.id ?? null : null;
  const [isOnline, setIsOnline] = useState<boolean>(navigator.onLine);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [isSyncing, setIsSyncing] = useState<boolean>(false);
  const queueRef = React.useRef<QueueItem[]>(queue);
  const isSyncingRef = React.useRef<boolean>(false);
  const syncTimerRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    queueRef.current = queue;
  }, [queue]);

  // Isolate queue per authenticated business workspace to avoid cross-tenant replay
  useEffect(() => {
    const key = getQueueStorageKey(activeBusinessId);
    if (!key) {
      queueRef.current = [];
      setQueue([]);
      return;
    }
    try {
      const stored = localStorage.getItem(key);
      const parsed: QueueItem[] = stored ? JSON.parse(stored) : [];
      queueRef.current = parsed;
      setQueue(parsed);
    } catch {
      queueRef.current = [];
      setQueue([]);
    }
  }, [activeBusinessId]);

  const persistQueue = React.useCallback((nextQueue: QueueItem[], businessIdOverride?: number | null) => {
    queueRef.current = nextQueue;
    setQueue(nextQueue);
    const key = getQueueStorageKey(businessIdOverride ?? activeBusinessId);
    if (key) {
      localStorage.setItem(key, JSON.stringify(nextQueue));
    }
  }, [activeBusinessId]);

  const triggerSync = React.useCallback(async (): Promise<{ processed: number; skipped: number; failed: number }> => {
    const snapshot = queueRef.current;
    if (!activeBusinessId || snapshot.length === 0 || isSyncingRef.current) {
      return { processed: 0, skipped: 0, failed: 0 };
    }

    isSyncingRef.current = true;
    setIsSyncing(true);
    try {
      const res = await api.pushSyncQueue(snapshot);
      const sentUuids = new Set(snapshot.map((item) => item.client_uuid));
      // Keep only transient retryable failures plus any items enqueued while sync was in flight
      const retryableFailedUuids = new Set(
        res.results
          .filter(
            (r: any) =>
              r.status === "FAILED" &&
              !(r.message || "").includes("Synchronization rejected (40")
          )
          .map((r: any) => r.client_uuid)
      );
      setQueue((prev) => {
        const remaining = prev.filter(
          (item) => !sentUuids.has(item.client_uuid) || retryableFailedUuids.has(item.client_uuid)
        );
        queueRef.current = remaining;
        const key = getQueueStorageKey(activeBusinessId);
        if (key) {
          localStorage.setItem(key, JSON.stringify(remaining));
        }
        return remaining;
      });

      return {
        processed: res.processed_count,
        skipped: res.skipped_count,
        failed: res.failed_count,
      };
    } catch (err) {
      console.error("Sync error:", err);
      return { processed: 0, skipped: 0, failed: snapshot.length };
    } finally {
      isSyncingRef.current = false;
      setIsSyncing(false);
    }
  }, [activeBusinessId]);

  const triggerSyncRef = React.useRef(triggerSync);
  useEffect(() => {
    triggerSyncRef.current = triggerSync;
  }, [triggerSync]);

  useEffect(() => {
    const handleOnline = () => {
      setIsOnline(true);
      void triggerSyncRef.current();
    };
    const handleOffline = () => setIsOnline(false);

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
      if (syncTimerRef.current) {
        clearTimeout(syncTimerRef.current);
      }
    };
  }, []);

  const enqueueAction = async (action_type: string, payload: any): Promise<string> => {
    if (!activeBusinessId) {
      throw new Error("Active business workspace required before queueing offline actions.");
    }
    const client_uuid = "client-" + Math.random().toString(36).substring(2, 11) + "-" + Date.now();
    const item: QueueItem = {
      client_uuid,
      action_type,
      payload,
      created_at_client: new Date().toISOString(),
    };
    setQueue((prev) => {
      const updated = [...prev, item];
      persistQueue(updated, activeBusinessId);
      return updated;
    });

    // If online, attempt to sync after state commit
    if (navigator.onLine) {
      if (syncTimerRef.current) {
        clearTimeout(syncTimerRef.current);
      }
      syncTimerRef.current = setTimeout(() => {
        void triggerSyncRef.current();
      }, 100);
    }
    return client_uuid;
  };

  return (
    <OfflineSyncContext.Provider
      value={{
        isOnline,
        pendingCount: queue.length,
        queue,
        enqueueAction,
        triggerSync,
        syncNow: triggerSync,
        isSyncing,
      }}
    >
      {children}
    </OfflineSyncContext.Provider>
  );
};

export const useOfflineSync = () => useContext(OfflineSyncContext);
