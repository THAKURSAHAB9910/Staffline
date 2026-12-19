"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { ApiError, api } from "@/lib/api";
import type { AuditLog } from "@/lib/types";

export default function AuditTrailPage() {
  const { user } = useAuth();
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    if (user.role === "STAFF") {
      setLoading(false);
      return;
    }
    api
      .listAuditLogs(100)
      .then(setLogs)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Failed to load audit records.")
      )
      .finally(() => setLoading(false));
  }, [user]);

  return (
    <AppShell>
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Audit Trail</h1>
        <p className="mt-1 text-sm text-slate-600">
          Append-only record of credential submissions, state transitions, and administrative
          changes.
        </p>
      </div>

      {user?.role === "STAFF" ? (
        <div className="mt-4 rounded border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          Access restricted. Audit history is available to authorized managers and administrators.
        </div>
      ) : (
        <>
          {error && (
            <div className="mt-4 rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
              {error}
            </div>
          )}
          <div className="mt-5 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
            {loading ? (
              <div className="p-8 text-center text-sm text-slate-500">Loading audit logs...</div>
            ) : logs.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">No audit records found.</div>
            ) : (
              <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                  <tr>
                    <th className="px-4 py-3">Timestamp</th>
                    <th className="px-4 py-3">Actor</th>
                    <th className="px-4 py-3">Action</th>
                    <th className="px-4 py-3">Entity</th>
                    <th className="px-4 py-3">Summary</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {logs.map((entry) => (
                    <tr key={entry.id}>
                      <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-600">
                        {new Date(entry.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <div className="font-medium text-slate-900">{entry.actor_email}</div>
                        <div className="text-slate-500">{entry.actor_role}</div>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-800">
                        {entry.action}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-slate-600">
                        {entry.entity_type}#{entry.entity_id}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-700">{entry.summary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </AppShell>
  );
}
