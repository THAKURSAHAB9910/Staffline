"use client";

import { useParams } from "next/navigation";
import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type { Shift } from "@/lib/types";

export default function ShiftDetailPage() {
  const params = useParams<{ id: string }>();
  const shiftId = Number(params.id);
  const { user } = useAuth();

  const [shift, setShift] = useState<Shift | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  // Shift change form
  const [changeReason, setChangeReason] = useState("");
  const [replacementId, setReplacementId] = useState("");

  // Timesheet form
  const [tsStart, setTsStart] = useState("");
  const [tsEnd, setTsEnd] = useState("");
  const [tsBreak, setTsBreak] = useState("30");
  const [tsNotes, setTsNotes] = useState("");

  const loadShift = useCallback(async () => {
    if (!Number.isFinite(shiftId)) return;
    setLoading(true);
    setError(null);
    try {
      const s = await api.getShift(shiftId);
      setShift(s);
      setTsStart(s.start_at.slice(0, 16));
      setTsEnd(s.end_at.slice(0, 16));
      setTsBreak(String(s.break_minutes));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load shift.");
    } finally {
      setLoading(false);
    }
  }, [shiftId]);

  useEffect(() => {
    if (user) loadShift();
  }, [user, loadShift]);

  const isOwner = user?.id === shift?.staff_id;

  async function handleRequestChange(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setActionMsg(null);
    try {
      await api.createShiftChange({
        shift_id: shiftId,
        proposed_replacement_id: replacementId ? Number(replacementId) : null,
        reason: changeReason,
      });
      setChangeReason("");
      setReplacementId("");
      setActionMsg("Shift-change request submitted for manager review.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to submit shift-change request.");
    }
  }

  async function handleSubmitTimesheet(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setActionMsg(null);
    try {
      await api.submitTimesheet({
        shift_id: shiftId,
        actual_start_at: new Date(tsStart).toISOString(),
        actual_end_at: new Date(tsEnd).toISOString(),
        break_minutes: Number(tsBreak),
        notes: tsNotes || null,
      });
      setActionMsg("Timesheet submitted for review.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to submit timesheet.");
    }
  }

  async function handleCancelShift() {
    setError(null);
    setActionMsg(null);
    try {
      await api.cancelShift(shiftId);
      setActionMsg("Shift cancelled.");
      await loadShift();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to cancel shift.");
    }
  }

  return (
    <AppShell>
      {loading ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading shift details...
        </div>
      ) : error && !shift ? (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
          {error}
        </div>
      ) : (
        shift && (
          <div className="space-y-6">
            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="font-mono text-xs text-slate-500">
                    Shift #{shift.id} · {shift.shift_date}
                  </div>
                  <h1 className="mt-1 text-xl font-semibold text-slate-900">
                    {shift.role_title} ({shift.department})
                  </h1>
                  <p className="text-sm text-slate-600">
                    Assigned to {shift.staff_name} ({shift.staff_code}) · Window:{" "}
                    <span className="font-mono">
                      {new Date(shift.start_at).toISOString()} →{" "}
                      {new Date(shift.end_at).toISOString()}
                    </span>{" "}
                    · Break: {shift.break_minutes}m
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={shift.status} />
                  {user?.role !== "STAFF" && shift.status === "SCHEDULED" && (
                    <button
                      type="button"
                      onClick={handleCancelShift}
                      className="rounded border border-rose-300 bg-white px-3 py-1 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                    >
                      Cancel Shift
                    </button>
                  )}
                </div>
              </div>
            </section>

            {error && (
              <div
                role="alert"
                className="rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
              >
                {error}
              </div>
            )}
            {actionMsg && (
              <div className="rounded border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
                {actionMsg}
              </div>
            )}

            {isOwner && shift.status === "SCHEDULED" && (
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <form
                  onSubmit={handleRequestChange}
                  className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
                >
                  <h2 className="text-base font-semibold text-slate-900">Request Shift Change</h2>
                  <div className="mt-4 space-y-3">
                    <div>
                      <label htmlFor="sc-rep" className="block text-xs font-medium text-slate-700">
                        Proposed Replacement Staff ID (optional)
                      </label>
                      <input
                        id="sc-rep"
                        type="number"
                        min={1}
                        value={replacementId}
                        onChange={(e) => setReplacementId(e.target.value)}
                        placeholder="Leave blank to request cancellation"
                        className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label htmlFor="sc-reason" className="block text-xs font-medium text-slate-700">
                        Reason
                      </label>
                      <input
                        id="sc-reason"
                        required
                        minLength={5}
                        value={changeReason}
                        onChange={(e) => setChangeReason(e.target.value)}
                        className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                      />
                    </div>
                    <button
                      type="submit"
                      className="rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"
                    >
                      Submit Shift Change
                    </button>
                  </div>
                </form>

                <form
                  onSubmit={handleSubmitTimesheet}
                  className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
                >
                  <h2 className="text-base font-semibold text-slate-900">Submit Timesheet</h2>
                  <div className="mt-4 space-y-3">
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label htmlFor="ts-start" className="block text-xs font-medium text-slate-700">
                          Actual Start
                        </label>
                        <input
                          id="ts-start"
                          type="datetime-local"
                          required
                          value={tsStart}
                          onChange={(e) => setTsStart(e.target.value)}
                          className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                        />
                      </div>
                      <div>
                        <label htmlFor="ts-end" className="block text-xs font-medium text-slate-700">
                          Actual End
                        </label>
                        <input
                          id="ts-end"
                          type="datetime-local"
                          required
                          value={tsEnd}
                          onChange={(e) => setTsEnd(e.target.value)}
                          className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                        />
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label htmlFor="ts-break" className="block text-xs font-medium text-slate-700">
                          Break (minutes)
                        </label>
                        <input
                          id="ts-break"
                          type="number"
                          min={0}
                          max={360}
                          value={tsBreak}
                          onChange={(e) => setTsBreak(e.target.value)}
                          className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                        />
                      </div>
                      <div>
                        <label htmlFor="ts-notes" className="block text-xs font-medium text-slate-700">
                          Notes
                        </label>
                        <input
                          id="ts-notes"
                          value={tsNotes}
                          onChange={(e) => setTsNotes(e.target.value)}
                          className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                        />
                      </div>
                    </div>
                    <button
                      type="submit"
                      className="rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"
                    >
                      Submit Timesheet
                    </button>
                  </div>
                </form>
              </div>
            )}
          </div>
        )
      )}
    </AppShell>
  );
}
