"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type { StaffRole, StaffSummary } from "@/lib/types";

export default function StaffDirectoryPage() {
  const { user } = useAuth();
  const [staffList, setStaffList] = useState<StaffSummary[]>([]);
  const [search, setSearch] = useState("");
  const [department, setDepartment] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [formState, setFormState] = useState({
    staff_code: "",
    full_name: "",
    work_email: "",
    department: "Emergency",
    job_role: "Registered Nurse",
    role: "STAFF" as StaffRole,
    password: "",
  });
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const loadStaff = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listStaff({
        search: search || undefined,
        department: department || undefined,
      });
      setStaffList(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load staff directory.");
    } finally {
      setLoading(false);
    }
  }, [search, department]);

  useEffect(() => {
    if (user) {
      loadStaff();
    }
  }, [user, loadStaff]);

  async function handleCreateStaff(e: React.FormEvent) {
    e.preventDefault();
    setCreateError(null);
    setCreating(true);
    try {
      await api.createStaff(formState);
      setShowCreate(false);
      setFormState({
        staff_code: "",
        full_name: "",
        work_email: "",
        department: "Emergency",
        job_role: "Registered Nurse",
        role: "STAFF",
        password: "",
      });
      await loadStaff();
    } catch (err) {
      setCreateError(err instanceof ApiError ? err.message : "Unable to create staff profile.");
    } finally {
      setCreating(false);
    }
  }

  return (
    <AppShell>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Staff Directory</h1>
          <p className="mt-1 text-sm text-slate-600">
            {user?.role === "MANAGER"
              ? `Showing authorized staff in the ${user.department} department.`
              : user?.role === "ADMIN"
                ? "Showing all workforce staff profiles."
                : "Showing your personal staff profile."}
          </p>
        </div>
        {user?.role === "ADMIN" && (
          <button
            type="button"
            onClick={() => setShowCreate((prev) => !prev)}
            className="rounded bg-teal-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-teal-800"
          >
            {showCreate ? "Cancel" : "Add Staff Profile"}
          </button>
        )}
      </div>

      {showCreate && user?.role === "ADMIN" && (
        <form
          onSubmit={handleCreateStaff}
          className="mt-5 rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
        >
          <h2 className="text-base font-semibold text-slate-900">Create Staff Profile</h2>
          {createError && (
            <div className="mt-3 rounded border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">
              {createError}
            </div>
          )}
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Staff Code</label>
              <input
                required
                value={formState.staff_code}
                onChange={(e) => setFormState({ ...formState, staff_code: e.target.value })}
                placeholder="STF-2099"
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Full Name</label>
              <input
                required
                value={formState.full_name}
                onChange={(e) => setFormState({ ...formState, full_name: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Work Email</label>
              <input
                type="email"
                required
                value={formState.work_email}
                onChange={(e) => setFormState({ ...formState, work_email: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Department</label>
              <input
                required
                value={formState.department}
                onChange={(e) => setFormState({ ...formState, department: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Job Role</label>
              <input
                required
                value={formState.job_role}
                onChange={(e) => setFormState({ ...formState, job_role: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Access Role</label>
              <select
                value={formState.role}
                onChange={(e) =>
                  setFormState({ ...formState, role: e.target.value as StaffRole })
                }
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="STAFF">STAFF</option>
                <option value="MANAGER">MANAGER</option>
                <option value="ADMIN">ADMIN</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Initial Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={formState.password}
                onChange={(e) => setFormState({ ...formState, password: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div className="mt-4 flex justify-end">
            <button
              type="submit"
              disabled={creating}
              className="rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60"
            >
              {creating ? "Creating..." : "Create Profile"}
            </button>
          </div>
        </form>
      )}

      <div className="mt-5 flex flex-wrap gap-3">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by name, code, or email..."
          className="w-full max-w-xs rounded border border-slate-300 bg-white px-3 py-1.5 text-sm focus:border-teal-600 focus:outline-none"
        />
        {user?.role === "ADMIN" && (
          <select
            value={department}
            onChange={(e) => setDepartment(e.target.value)}
            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-sm"
          >
            <option value="">All Departments</option>
            <option value="Emergency">Emergency</option>
            <option value="ICU">ICU</option>
            <option value="Operations">Operations</option>
          </select>
        )}
      </div>

      {error && (
        <div className="mt-4 rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      <div className="mt-4 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading staff records...</div>
        ) : staffList.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No staff profiles match your current filter.
          </div>
        ) : (
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
              <tr>
                <th className="px-4 py-3">Staff ID</th>
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Department</th>
                <th className="px-4 py-3">Job Role</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Access</th>
                <th className="px-4 py-3 text-right">Profile</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {staffList.map((member) => (
                <tr key={member.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">
                    {member.staff_code}
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{member.full_name}</div>
                    <div className="text-xs text-slate-500">{member.work_email}</div>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{member.department}</td>
                  <td className="px-4 py-3 text-slate-700">{member.job_role}</td>
                  <td className="px-4 py-3">
                    <StatusBadge status={member.employment_status} />
                  </td>
                  <td className="px-4 py-3 text-xs font-medium text-slate-600">{member.role}</td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      href={`/staff/${member.id}`}
                      className="rounded border border-teal-700 px-2.5 py-1 text-xs font-semibold text-teal-800 hover:bg-teal-50"
                    >
                      View Credentials
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </AppShell>
  );
}
