"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type { Timesheet } from "@/lib/types";

export default function TimesheetsPage() {
  const { user } = useAuth();
  const [timesheets, setTimesheets] = useState<Timesheet[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const [rejectingId, setRejectingId] = useState<number | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [resubmittingId, setResubmittingId] = useState<number | null>(null);
  const [resubStart, setResubStart] = useState("");
  const [resubEnd, setResubEnd] = useState("");
  const [resubBreak, setResubBreak] = useState("0");

  const loadAll = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      setTimesheets(await api.listTimesheets());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load timesheets.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleDecision(id: number, decision: "APPROVED" | "REJECTED", reason?: string) {
    setError(null);
    setActionMsg(null);
    try {
      await api.decideTimesheet(id, { decision, review_reason: reason });
      setRejectingId(null);
      setRejectReason("");
      setActionMsg(`Timesheet #${id} ${decision.toLowerCase()}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Decision failed.");
    }
  }

  async function handleResubmit(id: number) {
    setError(null);
    setActionMsg(null);
    try {
      await api.resubmitTimesheet(id, {
        actual_start_at: new Date(resubStart).toISOString(),
        actual_end_at: new Date(resubEnd).toISOString(),
        break_minutes: Number(resubBreak),
        notes: "Corrected and resubmitted.",
      });
      setResubmittingId(null);
      setActionMsg(`Timesheet #${id} resubmitted.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Resubmission failed.");
    }
  }

  return (
    <AppShell>
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Timesheets</h1>
        <p className="mt-1 text-sm text-slate-600">
          Recorded shift hours compared against scheduled hours, with manager review and audit
          history.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {error}
        </div>
      )}
      {actionMsg && (
        <div className="mt-4 rounded border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {actionMsg}
        </div>
      )}

      <section className="mt-5 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading timesheets...</div>
        ) : timesheets.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No timesheets submitted yet. Open an assigned shift on the Schedule page to record
            hours.
          </div>
        ) : (
          <div className="divide-y divide-slate-200">
            {timesheets.map((ts) => {
              const isOwner = user?.id === ts.staff_id;
              const canReview =
                user &&
                user.role !== "STAFF" &&
                user.id !== ts.staff_id &&
                (user.role === "ADMIN" || user.department === ts.department);
              return (
                <div key={ts.id} className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">
                          {ts.staff_name} · Shift #{ts.shift_id} ({ts.shift_date})
                        </span>
                        <StatusBadge status={ts.status} />
                        <span className="font-mono text-xs text-slate-500">
                          rev {ts.revision_count}
                        </span>
                      </div>
                      <div className="mt-1 text-xs text-slate-600">
                        Scheduled: {ts.scheduled_minutes}m · Recorded: {ts.recorded_minutes}m (break{" "}
                        {ts.break_minutes}m) · Variance:{" "}
                        <span
                          className={
                            ts.variance_minutes !== 0 ? "font-semibold text-amber-800" : ""
                          }
                        >
                          {ts.variance_minutes >= 0 ? "+" : ""}
                          {ts.variance_minutes}m
                        </span>
                      </div>
                      {ts.review_reason && (
                        <div className="mt-1 text-xs text-rose-700">
                          Review note: {ts.review_reason}
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {isOwner && ts.status === "REJECTED" && (
                        <button
                          type="button"
                          onClick={() => {
                            setResubmittingId(ts.id);
                            setResubStart(ts.actual_start_at.slice(0, 16));
                            setResubEnd(ts.actual_end_at.slice(0, 16));
                            setResubBreak(String(ts.break_minutes));
                          }}
                          className="rounded bg-teal-700 px-3 py-1 text-xs font-semibold text-white hover:bg-teal-800"
                        >
                          Correct &amp; Resubmit
                        </button>
                      )}
                      {canReview && ts.status === "SUBMITTED" && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleDecision(ts.id, "APPROVED")}
                            className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => setRejectingId(ts.id)}
                            className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-800"
                          >
                            Reject
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  {isOwner && resubmittingId === ts.id && (
                    <div className="mt-3 grid grid-cols-1 gap-2 rounded border border-slate-200 bg-slate-50 p-3 sm:grid-cols-4">
                      <input
                        type="datetime-local"
                        value={resubStart}
                        onChange={(e) => setResubStart(e.target.value)}
                        className="rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                      <input
                        type="datetime-local"
                        value={resubEnd}
                        onChange={(e) => setResubEnd(e.target.value)}
                        className="rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                      <input
                        type="number"
                        min={0}
                        value={resubBreak}
                        onChange={(e) => setResubBreak(e.target.value)}
                        className="rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => handleResubmit(ts.id)}
                          className="rounded bg-teal-700 px-3 py-1 text-xs font-semibold text-white"
                        >
                          Submit
                        </button>
                        <button
                          type="button"
                          onClick={() => setResubmittingId(null)}
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}

                  {canReview && rejectingId === ts.id && (
                    <div className="mt-3 flex flex-wrap gap-2 rounded border border-rose-200 bg-rose-50 p-3">
                      <input
                        type="text"
                        placeholder="Enter required rejection reason..."
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                        className="flex-1 rounded border border-rose-300 bg-white px-3 py-1.5 text-sm"
                      />
                      <button
                        type="button"
                        onClick={() => handleDecision(ts.id, "REJECTED", rejectReason)}
                        className="rounded bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white"
                      >
                        Confirm Reject
                      </button>
                      <button
                        type="button"
                        onClick={() => setRejectingId(null)}
                        className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs"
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
      </section>
    </AppShell>
  );
}
