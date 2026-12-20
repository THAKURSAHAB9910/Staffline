"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { ApiError, api } from "@/lib/api";
import type { LeaveRequest, ShiftChangeRequest, Timesheet } from "@/lib/types";

export default function ApprovalsPage() {
  const { user } = useAuth();
  const [shiftChanges, setShiftChanges] = useState<ShiftChangeRequest[]>([]);
  const [leaves, setLeaves] = useState<LeaveRequest[]>([]);
  const [timesheets, setTimesheets] = useState<Timesheet[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rejectKey, setRejectKey] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  const loadQueue = useCallback(async () => {
    if (!user || user.role === "STAFF") {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [sc, lv, ts] = await Promise.all([
        api.listShiftChanges("PENDING"),
        api.listLeaveRequests("PENDING"),
        api.listTimesheets("SUBMITTED"),
      ]);
      setShiftChanges(sc);
      setLeaves(lv);
      setTimesheets(ts);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load approval queue.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  async function decide(
    kind: "sc" | "lv" | "ts",
    id: number,
    decision: "APPROVED" | "REJECTED",
    reason?: string
  ) {
    setError(null);
    try {
      if (kind === "sc") {
        await api.decideShiftChange(id, { decision, review_reason: reason });
      } else if (kind === "lv") {
        await api.decideLeaveRequest(id, { decision, review_reason: reason });
      } else {
        await api.decideTimesheet(id, { decision, review_reason: reason });
      }
      setRejectKey(null);
      setRejectReason("");
      await loadQueue();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Decision failed.");
    }
  }

  return (
    <AppShell>
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Manager Approval Queue</h1>
        <p className="mt-1 text-sm text-slate-600">
          Pending department shift changes, leave applications, and submitted timesheets.
        </p>
      </div>

      {user?.role === "STAFF" ? (
        <div className="mt-4 rounded border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          Access restricted. Only managers and administrators can access the approval queue.
        </div>
      ) : (
        <>
          {error && (
            <div
              role="alert"
              className="mt-4 rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
            >
              {error}
            </div>
          )}

          {loading ? (
            <div className="mt-5 rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
              Loading pending approvals...
            </div>
          ) : (
            <div className="mt-5 space-y-6">
              <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
                <div className="border-b border-slate-200 px-5 py-3">
                  <h2 className="text-sm font-semibold text-slate-900">
                    Shift-Change Requests ({shiftChanges.length})
                  </h2>
                </div>
                {shiftChanges.length === 0 ? (
                  <div className="p-4 text-sm text-slate-500">No pending shift-change requests.</div>
                ) : (
                  <div className="divide-y divide-slate-100">
                    {shiftChanges.map((sc) => (
                      <div key={sc.id} className="p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="text-sm">
                            <span className="font-semibold">{sc.requester_name}</span> · Shift #
                            {sc.shift_id} ({sc.shift_date}) · Replacement:{" "}
                            {sc.proposed_replacement_name || "Cancel shift"}
                            <div className="text-xs text-slate-600">Reason: {sc.reason}</div>
                          </div>
                          {user?.id !== sc.requester_id && (
                            <div className="flex gap-2">
                              <button
                                type="button"
                                onClick={() => decide("sc", sc.id, "APPROVED")}
                                className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white"
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => setRejectKey(`sc-${sc.id}`)}
                                className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white"
                              >
                                Reject
                              </button>
                            </div>
                          )}
                        </div>
                        {rejectKey === `sc-${sc.id}` && (
                          <div className="mt-2 flex gap-2">
                            <input
                              type="text"
                              placeholder="Rejection reason..."
                              value={rejectReason}
                              onChange={(e) => setRejectReason(e.target.value)}
                              className="flex-1 rounded border border-rose-300 px-2 py-1 text-xs"
                            />
                            <button
                              type="button"
                              onClick={() => decide("sc", sc.id, "REJECTED", rejectReason)}
                              className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white"
                            >
                              Confirm
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
                <div className="border-b border-slate-200 px-5 py-3">
                  <h2 className="text-sm font-semibold text-slate-900">
                    Leave Requests ({leaves.length})
                  </h2>
                </div>
                {leaves.length === 0 ? (
                  <div className="p-4 text-sm text-slate-500">No pending leave requests.</div>
                ) : (
                  <div className="divide-y divide-slate-100">
                    {leaves.map((lv) => (
                      <div key={lv.id} className="p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="text-sm">
                            <span className="font-semibold">{lv.staff_name}</span> ·{" "}
                            {lv.leave_type_name} ({lv.start_date} → {lv.end_date})
                            <div className="text-xs text-slate-600">Reason: {lv.reason}</div>
                          </div>
                          {user?.id !== lv.staff_id && (
                            <div className="flex gap-2">
                              <button
                                type="button"
                                onClick={() => decide("lv", lv.id, "APPROVED")}
                                className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white"
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => setRejectKey(`lv-${lv.id}`)}
                                className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white"
                              >
                                Reject
                              </button>
                            </div>
                          )}
                        </div>
                        {rejectKey === `lv-${lv.id}` && (
                          <div className="mt-2 flex gap-2">
                            <input
                              type="text"
                              placeholder="Rejection reason..."
                              value={rejectReason}
                              onChange={(e) => setRejectReason(e.target.value)}
                              className="flex-1 rounded border border-rose-300 px-2 py-1 text-xs"
                            />
                            <button
                              type="button"
                              onClick={() => decide("lv", lv.id, "REJECTED", rejectReason)}
                              className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white"
                            >
                              Confirm
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
                <div className="border-b border-slate-200 px-5 py-3">
                  <h2 className="text-sm font-semibold text-slate-900">
                    Submitted Timesheets ({timesheets.length})
                  </h2>
                </div>
                {timesheets.length === 0 ? (
                  <div className="p-4 text-sm text-slate-500">No submitted timesheets.</div>
                ) : (
                  <div className="divide-y divide-slate-100">
                    {timesheets.map((ts) => (
                      <div key={ts.id} className="p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="text-sm">
                            <span className="font-semibold">{ts.staff_name}</span> · Shift #
                            {ts.shift_id} ({ts.shift_date}) · {ts.recorded_minutes}m vs{" "}
                            {ts.scheduled_minutes}m
                          </div>
                          {user?.id !== ts.staff_id && (
                            <div className="flex gap-2">
                              <button
                                type="button"
                                onClick={() => decide("ts", ts.id, "APPROVED")}
                                className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white"
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => setRejectKey(`ts-${ts.id}`)}
                                className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white"
                              >
                                Reject
                              </button>
                            </div>
                          )}
                        </div>
                        {rejectKey === `ts-${ts.id}` && (
                          <div className="mt-2 flex gap-2">
                            <input
                              type="text"
                              placeholder="Rejection reason..."
                              value={rejectReason}
                              onChange={(e) => setRejectReason(e.target.value)}
                              className="flex-1 rounded border border-rose-300 px-2 py-1 text-xs"
                            />
                            <button
                              type="button"
                              onClick={() => decide("ts", ts.id, "REJECTED", rejectReason)}
                              className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white"
                            >
                              Confirm
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          )}
        </>
      )}
    </AppShell>
  );
}
