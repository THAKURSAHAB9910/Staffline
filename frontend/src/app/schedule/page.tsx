"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type { Shift, ShiftChangeRequest, StaffSummary } from "@/lib/types";

export default function SchedulePage() {
  const { user } = useAuth();
  const [shifts, setShifts] = useState<Shift[]>([]);
  const [changes, setChanges] = useState<ShiftChangeRequest[]>([]);
  const [staffList, setStaffList] = useState<StaffSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({
    staff_id: "",
    department: "Emergency",
    role_title: "Registered Nurse",
    start_at: "",
    end_at: "",
    break_minutes: "30",
    notes: "",
  });

  const loadAll = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const [s, c, st] = await Promise.all([
        api.listShifts(),
        api.listShiftChanges(),
        user.role !== "STAFF" ? api.listStaff() : Promise.resolve([]),
      ]);
      setShifts(s);
      setChanges(c);
      setStaffList(st);
      if (st.length > 0 && !form.staff_id) {
        setForm((prev) => ({
          ...prev,
          staff_id: String(st[0].id),
          department: st[0].department,
        }));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load schedule.");
    } finally {
      setLoading(false);
    }
  }, [user, form.staff_id]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleCreateShift(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setActionMsg(null);
    try {
      const created = await api.createShift({
        staff_id: Number(form.staff_id),
        department: form.department,
        role_title: form.role_title,
        start_at: new Date(form.start_at).toISOString(),
        end_at: new Date(form.end_at).toISOString(),
        break_minutes: Number(form.break_minutes),
        notes: form.notes || null,
      });
      setShowCreate(false);
      setActionMsg(
        `Scheduled shift #${created.id} (Credential readiness: ${created.credential_readiness}).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to schedule shift.");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Workforce Schedule</h1>
          <p className="mt-1 text-sm text-slate-600">
            Assigned shifts, overnight coverage, credential readiness indicators, and shift-change
            requests.
          </p>
        </div>
        {user?.role !== "STAFF" && (
          <button
            type="button"
            onClick={() => setShowCreate((p) => !p)}
            className="rounded bg-teal-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-teal-800"
          >
            {showCreate ? "Cancel" : "Schedule Shift"}
          </button>
        )}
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

      {showCreate && user?.role !== "STAFF" && (
        <form
          onSubmit={handleCreateShift}
          className="mt-5 rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
        >
          <h2 className="text-base font-semibold text-slate-900">Schedule New Shift</h2>
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="sh-staff" className="block text-xs font-medium text-slate-700">
                Staff Member
              </label>
              <select
                id="sh-staff"
                value={form.staff_id}
                onChange={(e) => {
                  const chosen = staffList.find((s) => s.id === Number(e.target.value));
                  setForm({
                    ...form,
                    staff_id: e.target.value,
                    department: chosen ? chosen.department : form.department,
                  });
                }}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              >
                {staffList.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.full_name} ({s.department})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="sh-role" className="block text-xs font-medium text-slate-700">
                Role Title
              </label>
              <input
                id="sh-role"
                required
                value={form.role_title}
                onChange={(e) => setForm({ ...form, role_title: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="sh-break" className="block text-xs font-medium text-slate-700">
                Break (minutes)
              </label>
              <input
                id="sh-break"
                type="number"
                min={0}
                max={360}
                value={form.break_minutes}
                onChange={(e) => setForm({ ...form, break_minutes: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="sh-start" className="block text-xs font-medium text-slate-700">
                Start Time
              </label>
              <input
                id="sh-start"
                type="datetime-local"
                required
                value={form.start_at}
                onChange={(e) => setForm({ ...form, start_at: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="sh-end" className="block text-xs font-medium text-slate-700">
                End Time
              </label>
              <input
                id="sh-end"
                type="datetime-local"
                required
                value={form.end_at}
                onChange={(e) => setForm({ ...form, end_at: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="sh-notes" className="block text-xs font-medium text-slate-700">
                Notes
              </label>
              <input
                id="sh-notes"
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div className="mt-4 flex justify-end">
            <button
              type="submit"
              className="rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"
            >
              Create Shift
            </button>
          </div>
        </form>
      )}

      <section className="mt-5 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-base font-semibold text-slate-900">Scheduled Shifts</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading schedule...</div>
        ) : shifts.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No shifts found.</div>
        ) : (
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
              <tr>
                <th className="px-4 py-3">Date</th>
                <th className="px-4 py-3">Staff</th>
                <th className="px-4 py-3">Role / Dept</th>
                <th className="px-4 py-3">Window (UTC)</th>
                <th className="px-4 py-3">Readiness</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {shifts.map((s) => (
                <tr key={s.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">{s.shift_date}</td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{s.staff_name}</div>
                    <div className="font-mono text-xs text-slate-500">{s.staff_code}</div>
                  </td>
                  <td className="px-4 py-3 text-slate-700">
                    {s.role_title} · {s.department}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-600">
                    {new Date(s.start_at).toISOString().slice(11, 16)}–
                    {new Date(s.end_at).toISOString().slice(11, 16)} ({s.scheduled_minutes}m)
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge
                      status={s.credential_readiness === "READY" ? "READY" : "ACTION_REQUIRED"}
                    />
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={s.status} />
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      href={`/schedule/${s.id}`}
                      className="rounded border border-teal-700 px-2.5 py-1 text-xs font-semibold text-teal-800 hover:bg-teal-50"
                    >
                      Open
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="mt-6 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-base font-semibold text-slate-900">Shift-Change Requests</h2>
        </div>
        {changes.length === 0 ? (
          <div className="p-6 text-center text-sm text-slate-500">
            No shift-change requests recorded.
          </div>
        ) : (
          <div className="divide-y divide-slate-200">
            {changes.map((c) => (
              <div key={c.id} className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-900">
                      Shift #{c.shift_id} ({c.shift_date})
                    </span>
                    <StatusBadge status={c.status} />
                  </div>
                  <div className="mt-1 text-xs text-slate-600">
                    Requester: {c.requester_name} · Replacement:{" "}
                    {c.proposed_replacement_name || "Cancel / Open"} · Reason: {c.reason}
                  </div>
                  {c.review_reason && (
                    <div className="mt-1 text-xs text-slate-500">
                      Review note: {c.review_reason}
                    </div>
                  )}
                </div>
                <Link
                  href={`/schedule/${c.shift_id}`}
                  className="text-xs font-semibold text-teal-800 hover:underline"
                >
                  View Shift →
                </Link>
              </div>
            ))}
          </div>
        )}
      </section>
    </AppShell>
  );
}
