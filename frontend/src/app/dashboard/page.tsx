"use client";

import Link from "next/link";
import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type { DailyWorkforceBrief, ManagerDashboard, StaffDashboard } from "@/lib/types";

export default function DashboardPage() {
  const { user } = useAuth();
  const [staffDash, setStaffDash] = useState<StaffDashboard | null>(null);
  const [mgrDash, setMgrDash] = useState<ManagerDashboard | null>(null);
  const [brief, setBrief] = useState<DailyWorkforceBrief | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    setLoading(true);
    setError(null);
    const tasks: Promise<void>[] = [
      api.getStaffDashboard().then(setStaffDash),
    ];
    if (user.role !== "STAFF") {
      tasks.push(api.getManagerDashboard().then(setMgrDash));
      tasks.push(api.getDailyWorkforceBrief().then(setBrief));
    }
    Promise.all(tasks)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to load dashboard."))
      .finally(() => setLoading(false));
  }, [user]);

  return (
    <AppShell>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Workforce Operations Dashboard</h1>
          <p className="mt-1 text-sm text-slate-600">
            Live database-backed operational status for {user?.full_name} ({user?.department}).
          </p>
        </div>
        <Link
          href="/notifications"
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          Notifications ({staffDash?.unread_notifications_count ?? 0} unread)
        </Link>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="mt-6 rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading operational metrics...
        </div>
      ) : (
        <div className="mt-6 space-y-6">
          {mgrDash && (
            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                <h2 className="text-base font-semibold text-slate-900">
                  Department Overview ({mgrDash.department})
                </h2>
                <div className="flex items-center gap-4">
                  <Link
                    href="/analytics"
                    className="text-xs font-semibold text-teal-800 hover:underline"
                  >
                    Workforce Analytics →
                  </Link>
                  <Link
                    href="/approvals"
                    className="text-xs font-semibold text-teal-800 hover:underline"
                  >
                    Open Approval Queue →
                  </Link>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Active Staff</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                    {mgrDash.active_staff_count}
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Upcoming Shifts</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-sky-700">
                    {mgrDash.upcoming_shifts_count}
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Pending Approvals (Shift / Leave / TS)</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-amber-700">
                    {mgrDash.pending_shift_changes_count} / {mgrDash.pending_leave_requests_count} /{" "}
                    {mgrDash.submitted_timesheets_count}
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Leave Overlap Pairs</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-orange-700">
                    {mgrDash.upcoming_leave_overlaps_count}
                  </div>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-6 text-xs text-slate-500">
                <span>Pending Credentials: {mgrDash.pending_credentials_count}</span>
                <span>Historical Approved Leaves: {mgrDash.historical_approved_leaves_count}</span>
                <span>
                  Historical Approved Timesheets: {mgrDash.historical_approved_timesheets_count}
                </span>
              </div>
            </section>
          )}

          {brief && (
            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">
                    Workforce Risk Radar & Readiness ({brief.department})
                  </h2>
                  <p className="text-xs text-slate-500">
                    Explainable operational readiness score and proactive risk findings.
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <Link
                    href="/assistant"
                    className="rounded bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
                  >
                    Open Workforce Copilot →
                  </Link>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Readiness Score (7d)</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-teal-800">
                    {brief.readiness_score} / 100
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">High-Severity Risks</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-rose-700">
                    {brief.critical_risks_count}
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Confirmed Conflicts</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-amber-700">
                    {brief.confirmed_conflicts_count}
                  </div>
                </div>
              </div>
              {brief.top_findings.length > 0 && (
                <ul className="mt-3 space-y-1.5 text-xs text-slate-700">
                  {brief.top_findings.slice(0, 3).map((f) => (
                    <li
                      key={f.finding_id}
                      className="rounded border border-slate-100 bg-slate-50 px-3 py-2"
                    >
                      <span className="font-semibold text-slate-900">[{f.severity}]</span>{" "}
                      {f.explanation}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {staffDash && (
            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                <h2 className="text-base font-semibold text-slate-900">My Operational Summary</h2>
                <StatusBadge
                  status={
                    staffDash.credential_readiness_status === "READY"
                      ? "READY"
                      : "ACTION_REQUIRED"
                  }
                />
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Upcoming Shifts</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                    {staffDash.upcoming_shifts.length}
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Pending Shift Changes</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-amber-700">
                    {staffDash.pending_shift_changes_count}
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Pending / Upcoming Leave</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-sky-700">
                    {staffDash.pending_leave_count} / {staffDash.approved_leave_upcoming_count}
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Submitted / Rejected TS</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                    {staffDash.submitted_timesheets_count} / {staffDash.rejected_timesheets_count}
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Unread Notifications</div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-teal-800">
                    {staffDash.unread_notifications_count}
                  </div>
                </div>
              </div>

              <div className="mt-5">
                <h3 className="text-sm font-semibold text-slate-800">My Upcoming Shifts</h3>
                {staffDash.upcoming_shifts.length === 0 ? (
                  <p className="mt-2 text-sm text-slate-500">No upcoming shifts scheduled.</p>
                ) : (
                  <ul className="mt-2 divide-y divide-slate-100 rounded border border-slate-200">
                    {staffDash.upcoming_shifts.map((shift) => (
                      <li
                        key={shift.id}
                        className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-sm"
                      >
                        <div>
                          <span className="font-mono text-xs text-slate-500">
                            {shift.shift_date}
                          </span>{" "}
                          <span className="font-medium text-slate-900">{shift.role_title}</span> (
                          {shift.department})
                        </div>
                        <Link
                          href={`/schedule/${shift.id}`}
                          className="text-xs font-semibold text-teal-800 hover:underline"
                        >
                          View Shift →
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>
          )}
        </div>
      )}
    </AppShell>
  );
}
