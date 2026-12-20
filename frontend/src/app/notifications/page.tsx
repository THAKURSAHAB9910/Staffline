"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { ApiError, api } from "@/lib/api";
import type { NotificationItem } from "@/lib/types";

export default function NotificationsPage() {
  const { user } = useAuth();
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      setItems(await api.listNotifications(false));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load notifications.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function markRead(id: number) {
    setError(null);
    try {
      await api.markNotificationRead(id);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update notification.");
    }
  }

  async function markAllRead() {
    setError(null);
    try {
      await api.markAllNotificationsRead();
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to mark all read.");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Notifications</h1>
          <p className="mt-1 text-sm text-slate-600">
            In-app operational alerts for shift assignments, approval requests, and decisions.
          </p>
        </div>
        <button
          type="button"
          onClick={markAllRead}
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          Mark All Read
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      <section className="mt-5 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading notifications...</div>
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No notifications yet.</div>
        ) : (
          <div className="divide-y divide-slate-200">
            {items.map((n) => (
              <div
                key={n.id}
                className={`flex flex-wrap items-start justify-between gap-4 p-4 ${
                  !n.is_read ? "bg-teal-50/40" : ""
                }`}
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-900">{n.title}</span>
                    {!n.is_read && (
                      <span className="rounded bg-teal-700 px-1.5 py-0.5 text-[10px] font-bold uppercase text-white">
                        Unread
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-sm text-slate-700">{n.message}</p>
                  <div className="mt-1 font-mono text-xs text-slate-500">
                    {n.event_type} · {new Date(n.created_at).toLocaleString()}
                  </div>
                </div>
                {!n.is_read && (
                  <button
                    type="button"
                    onClick={() => markRead(n.id)}
                    className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Mark Read
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </AppShell>
  );
}
