"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type { StaffCredential } from "@/lib/types";

export default function ReviewsPage() {
  const { user } = useAuth();
  const [items, setItems] = useState<StaffCredential[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rejectingId, setRejectingId] = useState<number | null>(null);
  const [reasons, setReasons] = useState<Record<number, string>>({});

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const all = await api.listCredentials();
      setItems(
        all.filter(
          (c) => c.effective_status === "PENDING" || c.effective_status === "UNDER_REVIEW"
        )
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load review queue.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user && user.role !== "STAFF") {
      loadQueue();
    } else if (user) {
      setLoading(false);
    }
  }, [user, loadQueue]);

  async function handleTransition(
    credId: number,
    targetStatus: "UNDER_REVIEW" | "VERIFIED" | "REJECTED",
    rejectionReason?: string
  ) {
    setError(null);
    try {
      await api.transitionCredential(credId, {
        target_status: targetStatus,
        rejection_reason: rejectionReason,
      });
      setRejectingId(null);
      await loadQueue();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Transition failed.");
    }
  }

  return (
    <AppShell>
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Credential Review Queue</h1>
        <p className="mt-1 text-sm text-slate-600">
          Pending and in-review credential submissions requiring authorized verification.
        </p>
      </div>

      {user?.role === "STAFF" ? (
        <div className="mt-4 rounded border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          Access restricted. Only department managers and administrators can review credentials.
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
              <div className="p-8 text-center text-sm text-slate-500">
                Loading review queue...
              </div>
            ) : items.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">
                No credentials are currently awaiting review.
              </div>
            ) : (
              <div className="divide-y divide-slate-200">
                {items.map((cred) => {
                  const isSelf = user?.id === cred.staff_id;
                  return (
                    <div key={cred.id} className="p-5">
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div>
                          <div className="flex items-center gap-2">
                            <Link
                              href={`/staff/${cred.staff_id}`}
                              className="font-semibold text-teal-800 hover:underline"
                            >
                              {cred.staff_name}
                            </Link>
                            <span className="font-mono text-xs text-slate-500">
                              {cred.staff_code}
                            </span>
                            <span className="text-xs text-slate-500">
                              · {cred.staff_department}
                            </span>
                          </div>
                          <div className="mt-1 flex items-center gap-2">
                            <span className="text-sm font-medium text-slate-900">
                              {cred.credential_type_name}
                            </span>
                            <StatusBadge status={cred.effective_status} />
                          </div>
                          <div className="mt-1 text-xs text-slate-600">
                            Issued: <span className="font-mono">{cred.issue_date}</span> · Expires:{" "}
                            <span className="font-mono">{cred.expiry_date || "None"}</span>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          {cred.has_source_document && (
                            <button
                              type="button"
                              onClick={() =>
                                api.downloadCredentialDocument(
                                  cred.id,
                                  cred.source_document_original_name || "evidence"
                                )
                              }
                              className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                            >
                              Download Evidence
                            </button>
                          )}

                          {!isSelf && cred.effective_status === "PENDING" && (
                            <button
                              type="button"
                              onClick={() => handleTransition(cred.id, "UNDER_REVIEW")}
                              className="rounded bg-sky-700 px-3 py-1 text-xs font-semibold text-white hover:bg-sky-800"
                            >
                              Begin Review
                            </button>
                          )}

                          {!isSelf && cred.effective_status === "UNDER_REVIEW" && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleTransition(cred.id, "VERIFIED")}
                                className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                              >
                                Verify
                              </button>
                              <button
                                type="button"
                                onClick={() => setRejectingId(cred.id)}
                                className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-800"
                              >
                                Reject
                              </button>
                            </>
                          )}
                        </div>
                      </div>

                      {!isSelf && rejectingId === cred.id && (
                        <div className="mt-3 flex flex-wrap items-center gap-2 rounded border border-rose-200 bg-rose-50 p-3">
                          <input
                            type="text"
                            placeholder="Enter required rejection reason..."
                            value={reasons[cred.id] || ""}
                            onChange={(e) =>
                              setReasons({ ...reasons, [cred.id]: e.target.value })
                            }
                            className="flex-1 rounded border border-rose-300 bg-white px-3 py-1.5 text-sm"
                          />
                          <button
                            type="button"
                            onClick={() =>
                              handleTransition(cred.id, "REJECTED", reasons[cred.id] || "")
                            }
                            className="rounded bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white"
                          >
                            Confirm Reject
                          </button>
                          <button
                            type="button"
                            onClick={() => setRejectingId(null)}
                            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
                          >
                            Cancel
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </>
      )}
    </AppShell>
  );
}
