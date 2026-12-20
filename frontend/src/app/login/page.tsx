"use client";

import { useRouter } from "next/navigation";
import React, { useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { ApiError } from "@/lib/api";

const DEMO_ACCOUNTS = [
  { label: "Staff (Emergency)", email: "nurse.ed1@staffline.local" },
  { label: "Manager (Emergency)", email: "manager.ed@staffline.local" },
  { label: "Administrator", email: "admin@staffline.local" },
];

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await login(email, password);
      if (user.role === "STAFF") {
        router.push(`/staff/${user.id}`);
      } else {
        router.push("/staff");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-100 px-4">
      <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2.5">
          <span className="inline-flex h-8 w-8 items-center justify-center rounded bg-teal-700 text-xs font-bold text-white">
            SL
          </span>
          <div>
            <h1 className="text-lg font-semibold text-slate-900">Staffline</h1>
            <p className="text-xs text-slate-500">Healthcare Workforce Credential Operations</p>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-2 rounded-md border border-slate-200 bg-slate-50 p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => setMode("login")}
            className={`rounded py-1.5 transition ${
              mode === "login" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Log in
          </button>
          <button
            type="button"
            onClick={() => setMode("signup")}
            className={`rounded py-1.5 transition ${
              mode === "signup" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Sign up
          </button>
        </div>

        {mode === "signup" ? (
          <div className="mt-6 space-y-4">
            <div className="rounded-md border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
              <h2 className="font-semibold text-slate-900">Organization-Provisioned Access</h2>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                For healthcare workforce compliance and role-based access control, Staffline does
                not allow open public self-registration.
              </p>
              <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-slate-600">
                <li>
                  Contact your department <strong>Administrator</strong> to provision your staff
                  profile and initial credentials.
                </li>
                <li>
                  Administrators can create accounts via <strong>Staff Directory</strong>{" "}
                  (<code className="rounded bg-slate-200 px-1">/staff</code>) or bulk CSV import (
                  <code className="rounded bg-slate-200 px-1">/analytics</code>).
                </li>
              </ul>
            </div>
            <button
              type="button"
              onClick={() => setMode("login")}
              className="w-full rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"
            >
              Back to Log in
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          {error && (
            <div
              role="alert"
              className="rounded border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800"
            >
              {error}
            </div>
          )}

          <div>
            <label htmlFor="work_email" className="block text-sm font-medium text-slate-700">
              Work Email
            </label>
            <input
              id="work_email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@staffline.local"
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2 text-sm focus:border-teal-600 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="password" className="block text-sm font-medium text-slate-700">
              Password
            </label>
            <input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2 text-sm focus:border-teal-600 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60"
          >
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>
        )}

        <div className="mt-6 border-t border-slate-200 pt-4">
          <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Synthetic Demo Accounts (Local Seed)
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Seeded password: <code className="rounded bg-slate-100 px-1">StafflineDemo2026!</code>
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {DEMO_ACCOUNTS.map((acct) => (
              <button
                key={acct.email}
                type="button"
                onClick={() => {
                  setEmail(acct.email);
                  setPassword("StafflineDemo2026!");
                }}
                className="rounded border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                {acct.label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
