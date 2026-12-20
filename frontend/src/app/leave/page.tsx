"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type { LeaveBalance, LeaveRequest, LeaveType } from "@/lib/types";

export default function LeavePage() {
  const { user } = useAuth();
  const [types, setTypes] = useState<LeaveType[]>([]);
  const [balances, setBalances] = useState<LeaveBalance[]>([]);
  const [requests, setRequests] = useState<LeaveRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const [leaveTypeId, setLeaveTypeId] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [docFile, setDocFile] = useState<File | null>(null);

  const [rejectingId, setRejectingId] = useState<number | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  const loadAll = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const [t, b, r] = await Promise.all([
        api.listLeaveTypes(),
        api.getLeaveBalances(user.id, new Date().getFullYear()),
        api.listLeaveRequests(),
      ]);
      setTypes(t);
      setBalances(b);
      setRequests(r);
      if (t.length > 0 && !leaveTypeId) {
        setLeaveTypeId(String(t[0].id));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load leave records.");
    } finally {
      setLoading(false);
    }
  }, [user, leaveTypeId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleSubmitLeave(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setActionMsg(null);
    try {
      const created = await api.submitLeaveRequest({
        leave_type_id: Number(leaveTypeId),
        start_date: startDate,
        end_date: endDate,
        reason,
      });
      if (docFile) {
        await api.uploadLeaveDocument(created.id, docFile);
      }
      setStartDate("");
      setEndDate("");
      setReason("");
      setDocFile(null);
      setActionMsg("Leave application submitted for review.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to submit leave application.");
    }
  }

  async function handleDecision(id: number, decision: "APPROVED" | "REJECTED", reviewReason?: string) {
    setError(null);
    setActionMsg(null);
    try {
      await api.decideLeaveRequest(id, { decision, review_reason: reviewReason });
      setRejectingId(null);
      setRejectReason("");
      setActionMsg(`Leave request #${id} ${decision.toLowerCase()}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Decision failed.");
    }
  }

  async function handleCancel(id: number) {
    setError(null);
    try {
      await api.cancelLeaveRequest(id);
      setActionMsg(`Leave request #${id} cancelled.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Cancel failed.");
    }
  }

  return (
    <AppShell>
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Leave Management</h1>
        <p className="mt-1 text-sm text-slate-600">
          Configured leave entitlements, applications, supporting documents, and department
          approvals.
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

      <section className="mt-5 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900">My Leave Balances</h2>
        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
          {balances.map((b) => (
            <div key={b.leave_type_id} className="rounded border border-slate-200 bg-slate-50 p-3">
              <div className="text-sm font-semibold text-slate-900">{b.leave_type_name}</div>
              {b.configured ? (
                <div className="mt-1 text-xs text-slate-700">
                  Remaining: <span className="font-semibold">{b.remaining_days}</span> /{" "}
                  {b.total_days} days (Used: {b.used_days}, Pending: {b.pending_days})
                </div>
              ) : (
                <div className="mt-1 text-xs text-slate-500">
                  Entitlement not configured (Used: {b.used_days}d, Pending: {b.pending_days}d)
                </div>
              )}
            </div>
          ))}
        </div>
      </section>

      <form
        onSubmit={handleSubmitLeave}
        className="mt-5 rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
      >
        <h2 className="text-base font-semibold text-slate-900">Apply for Leave</h2>
        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-4">
          <div>
            <label htmlFor="lv-type" className="block text-xs font-medium text-slate-700">
              Leave Type
            </label>
            <select
              id="lv-type"
              value={leaveTypeId}
              onChange={(e) => setLeaveTypeId(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
            >
              {types.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.code})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="lv-start" className="block text-xs font-medium text-slate-700">
              Start Date
            </label>
            <input
              id="lv-start"
              type="date"
              required
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label htmlFor="lv-end" className="block text-xs font-medium text-slate-700">
              End Date
            </label>
            <input
              id="lv-end"
              type="date"
              required
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label htmlFor="lv-doc" className="block text-xs font-medium text-slate-700">
              Supporting Document (optional)
            </label>
            <input
              id="lv-doc"
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.txt"
              onChange={(e) => setDocFile(e.target.files?.[0] || null)}
              className="mt-1 w-full text-xs text-slate-600"
            />
          </div>
          <div className="sm:col-span-3">
            <label htmlFor="lv-reason" className="block text-xs font-medium text-slate-700">
              Reason
            </label>
            <input
              id="lv-reason"
              required
              minLength={5}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={loading || !leaveTypeId}
              className="w-full rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60"
            >
              Submit Leave Request
            </button>
          </div>
        </div>
      </form>

      <section className="mt-5 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-base font-semibold text-slate-900">Leave Requests</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading leave requests...</div>
        ) : requests.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No leave requests found.</div>
        ) : (
          <div className="divide-y divide-slate-200">
            {requests.map((r) => {
              const isOwner = user?.id === r.staff_id;
              const canReview =
                user &&
                user.role !== "STAFF" &&
                user.id !== r.staff_id &&
                (user.role === "ADMIN" || user.department === r.department);
              return (
                <div key={r.id} className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">
                          {r.staff_name} · {r.leave_type_name}
                        </span>
                        <StatusBadge status={r.status} />
                      </div>
                      <div className="mt-1 text-xs text-slate-600">
                        <span className="font-mono">
                          {r.start_date} → {r.end_date}
                        </span>{" "}
                        ({r.days_requested} day(s)) · {r.department}
                      </div>
                      <div className="mt-1 text-xs text-slate-700">Reason: {r.reason}</div>
                      {r.review_reason && (
                        <div className="mt-1 text-xs text-slate-500">
                          Review note: {r.review_reason}
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {r.has_supporting_document && (
                        <button
                          type="button"
                          onClick={() =>
                            api.downloadLeaveDocument(
                              r.id,
                              r.supporting_doc_original_name || "supporting-doc"
                            )
                          }
                          className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Download Document
                        </button>
                      )}
                      {isOwner && r.status === "PENDING" && (
                        <button
                          type="button"
                          onClick={() => handleCancel(r.id)}
                          className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Cancel
                        </button>
                      )}
                      {canReview && r.status === "PENDING" && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleDecision(r.id, "APPROVED")}
                            className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => setRejectingId(r.id)}
                            className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-800"
                          >
                            Reject
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                  {canReview && rejectingId === r.id && (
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
                        onClick={() => handleDecision(r.id, "REJECTED", rejectReason)}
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
