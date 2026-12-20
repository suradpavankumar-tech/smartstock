import React, { createContext, useContext, useState, useEffect } from "react";
import { api } from "../services/api";
import { OfflineQueueItem, SyncItemResult } from "../types";
import { useAuth } from "./AuthContext";

export type QueueItem = OfflineQueueItem;

export interface FailedQueueItem extends QueueItem {
  error_message: string;
  failed_at: string;
}

export interface SyncResultSummary {
  processed: number;
  skipped: number;
  failed: number;
}

interface OfflineSyncContextType {
  isOnline: boolean;
  pendingCount: number;
  failedCount: number;
  queue: QueueItem[];
  failedItems: FailedQueueItem[];
  lastSyncedAt: string | null;
  enqueueAction: (action_type: string, payload: Record<string, unknown>) => Promise<string>;
  triggerSync: () => Promise<SyncResultSummary>;
  syncNow: () => Promise<SyncResultSummary>;
  retryFailedItem: (clientUuid: string) => Promise<void>;
  discardFailedItem: (clientUuid: string) => void;
  isSyncing: boolean;
}

const OfflineSyncContext = createContext<OfflineSyncContextType>({
  isOnline: true,
  pendingCount: 0,
  failedCount: 0,
  queue: [],
  failedItems: [],
  lastSyncedAt: null,
  enqueueAction: async () => "",
  triggerSync: async () => ({ processed: 0, skipped: 0, failed: 0 }),
  syncNow: async () => ({ processed: 0, skipped: 0, failed: 0 }),
  retryFailedItem: async () => {},
  discardFailedItem: () => {},
  isSyncing: false,
});

const getQueueStorageKey = (businessId?: number | null): string | null =>
  businessId ? `smartstock_offline_queue_biz_${businessId}` : null;

const getFailedStorageKey = (businessId?: number | null): string | null =>
  businessId ? `smartstock_offline_failed_biz_${businessId}` : null;

const getLastSyncStorageKey = (businessId?: number | null): string | null =>
  businessId ? `smartstock_offline_last_sync_biz_${businessId}` : null;

const safeSetItem = (key: string | null, value: string) => {
  if (!key) return;
  try {
    localStorage.setItem(key, value);
  } catch {
    // Ignore storage quota errors
  }
};

export const OfflineSyncProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { currentBusiness, isAuthenticated } = useAuth();
  const activeBusinessId = isAuthenticated ? currentBusiness?.id ?? null : null;
  const [isOnline, setIsOnline] = useState<boolean>(navigator.onLine);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [failedItems, setFailedItems] = useState<FailedQueueItem[]>([]);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);
  const [isSyncing, setIsSyncing] = useState<boolean>(false);

  const queueRef = React.useRef<QueueItem[]>(queue);
  const failedRef = React.useRef<FailedQueueItem[]>(failedItems);
  const isSyncingRef = React.useRef<boolean>(false);
  const syncTimerRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    queueRef.current = queue;
  }, [queue]);

  useEffect(() => {
    failedRef.current = failedItems;
  }, [failedItems]);

  // Isolate queue & failed items per authenticated business workspace to avoid cross-tenant replay
  useEffect(() => {
    const queueKey = getQueueStorageKey(activeBusinessId);
    const failedKey = getFailedStorageKey(activeBusinessId);
    const lastSyncKey = getLastSyncStorageKey(activeBusinessId);

    if (!queueKey) {
      queueRef.current = [];
      failedRef.current = [];
      setQueue([]);
      setFailedItems([]);
      setLastSyncedAt(null);
      return;
    }

    let loadedQueue: QueueItem[] = [];
    try {
      const stored = localStorage.getItem(queueKey);
      loadedQueue = stored ? JSON.parse(stored) : [];
    } catch {
      loadedQueue = [];
    }
    queueRef.current = loadedQueue;
    setQueue(loadedQueue);

    let loadedFailed: FailedQueueItem[] = [];
    try {
      const storedFailed = failedKey ? localStorage.getItem(failedKey) : null;
      loadedFailed = storedFailed ? JSON.parse(storedFailed) : [];
    } catch {
      loadedFailed = [];
    }
    failedRef.current = loadedFailed;
    setFailedItems(loadedFailed);

    try {
      setLastSyncedAt(lastSyncKey ? localStorage.getItem(lastSyncKey) : null);
    } catch {
      setLastSyncedAt(null);
    }

    // Auto-sync any pending items when loading a workspace while online
    if (loadedQueue.length > 0 && navigator.onLine) {
      if (syncTimerRef.current) clearTimeout(syncTimerRef.current);
      syncTimerRef.current = setTimeout(() => {
        void triggerSyncRef.current();
      }, 500);
    }
  }, [activeBusinessId]);

  const persistQueue = React.useCallback(
    (nextQueue: QueueItem[], businessIdOverride?: number | null) => {
      queueRef.current = nextQueue;
      setQueue(nextQueue);
      safeSetItem(getQueueStorageKey(businessIdOverride ?? activeBusinessId), JSON.stringify(nextQueue));
    },
    [activeBusinessId]
  );

  const persistFailed = React.useCallback(
    (nextFailed: FailedQueueItem[], businessIdOverride?: number | null) => {
      failedRef.current = nextFailed;
      setFailedItems(nextFailed);
      safeSetItem(getFailedStorageKey(businessIdOverride ?? activeBusinessId), JSON.stringify(nextFailed));
    },
    [activeBusinessId]
  );

  const triggerSync = React.useCallback(async (): Promise<SyncResultSummary> => {
    const snapshot = queueRef.current;
    if (!activeBusinessId || snapshot.length === 0 || isSyncingRef.current) {
      return { processed: 0, skipped: 0, failed: 0 };
    }

    isSyncingRef.current = true;
    setIsSyncing(true);
    try {
      const res = await api.pushSyncQueue(snapshot);
      const sentById = new Map(snapshot.map((item) => [item.client_uuid, item]));
      const sentUuids = new Set(snapshot.map((item) => item.client_uuid));

      const retryableFailedUuids = new Set<string>();
      const newlyRejected: FailedQueueItem[] = [];

      res.results.forEach((r: SyncItemResult) => {
        if (r.status !== "FAILED") return;
        const msg = r.message || "Synchronization failed";
        const isPermanentRejection = msg.includes("Synchronization rejected (40");
        if (isPermanentRejection) {
          const original = sentById.get(r.client_uuid);
          if (original) {
            newlyRejected.push({
              ...original,
              error_message: msg,
              failed_at: new Date().toISOString(),
            });
          }
        } else {
          retryableFailedUuids.add(r.client_uuid);
        }
      });

      const remaining = queueRef.current.filter(
        (item) => !sentUuids.has(item.client_uuid) || retryableFailedUuids.has(item.client_uuid)
      );
      persistQueue(remaining, activeBusinessId);

      if (newlyRejected.length > 0) {
        const existingIds = new Set(failedRef.current.map((f) => f.client_uuid));
        const merged = [
          ...newlyRejected.filter((f) => !existingIds.has(f.client_uuid)),
          ...failedRef.current,
        ];
        persistFailed(merged, activeBusinessId);
      }

      if (res.processed_count > 0 || res.skipped_count > 0) {
        const nowIso = new Date().toISOString();
        setLastSyncedAt(nowIso);
        safeSetItem(getLastSyncStorageKey(activeBusinessId), nowIso);
      }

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
  }, [activeBusinessId, persistQueue, persistFailed]);

  const triggerSyncRef = React.useRef(triggerSync);
  useEffect(() => {
    triggerSyncRef.current = triggerSync;
  }, [triggerSync]);

  // Listen to browser online/offline events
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

  // Periodic 30-second auto-retry when online with pending items
  useEffect(() => {
    if (!isOnline || queue.length === 0 || !activeBusinessId) return;
    const interval = setInterval(() => {
      if (navigator.onLine && queueRef.current.length > 0 && !isSyncingRef.current) {
        void triggerSyncRef.current();
      }
    }, 30000);
    return () => clearInterval(interval);
  }, [isOnline, queue.length, activeBusinessId]);

  const enqueueAction = async (
    action_type: string,
    payload: Record<string, unknown>
  ): Promise<string> => {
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
    const nextQueue = [...queueRef.current, item];
    persistQueue(nextQueue, activeBusinessId);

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

  const retryFailedItem = async (clientUuid: string): Promise<void> => {
    if (!activeBusinessId) return;
    const target = failedRef.current.find((f) => f.client_uuid === clientUuid);
    if (!target) return;

    const { error_message: _err, failed_at: _fa, ...cleanItem } = target;
    persistFailed(
      failedRef.current.filter((f) => f.client_uuid !== clientUuid),
      activeBusinessId
    );
    persistQueue([...queueRef.current, cleanItem], activeBusinessId);

    if (navigator.onLine) {
      await triggerSyncRef.current();
    }
  };

  const discardFailedItem = (clientUuid: string): void => {
    if (!activeBusinessId) return;
    persistFailed(
      failedRef.current.filter((f) => f.client_uuid !== clientUuid),
      activeBusinessId
    );
  };

  return (
    <OfflineSyncContext.Provider
      value={{
        isOnline,
        pendingCount: queue.length,
        failedCount: failedItems.length,
        queue,
        failedItems,
        lastSyncedAt,
        enqueueAction,
        triggerSync,
        syncNow: triggerSync,
        retryFailedItem,
        discardFailedItem,
        isSyncing,
      }}
    >
      {children}
    </OfflineSyncContext.Provider>
  );
};

export const useOfflineSync = () => useContext(OfflineSyncContext);
