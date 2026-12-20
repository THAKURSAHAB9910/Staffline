"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import React, { useEffect } from "react";
import { useAuth } from "./AuthProvider";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [loading, user, router]);

  if (loading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading workspace session...
      </div>
    );
  }

  const navItems = [
    { href: "/dashboard", label: "Dashboard" },
    { href: "/schedule", label: "Schedule" },
    { href: "/leave", label: "Leave" },
    { href: "/timesheets", label: "Timesheets" },
    ...(user.role !== "STAFF" ? [{ href: "/approvals", label: "Approvals" }] : []),
    ...(user.role !== "STAFF" ? [{ href: "/analytics", label: "Analytics" }] : []),
    { href: "/staff", label: "Directory" },
    { href: `/staff/${user.id}`, label: "My Profile" },
    ...(user.role !== "STAFF" ? [{ href: "/reviews", label: "Review Queue" }] : []),
    { href: "/catalogue", label: "Catalogue" },
    { href: "/policies", label: "Policies" },
    { href: "/assistant", label: "Assistant" },
    { href: "/notifications", label: "Notifications" },
    ...(user.role !== "STAFF" ? [{ href: "/audit", label: "Audit Trail" }] : []),
  ];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-6">
            <Link href="/staff" className="flex items-center gap-2">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded bg-teal-700 text-xs font-bold text-white">
                SL
              </span>
              <span className="text-base font-semibold tracking-tight text-slate-900">
                Staffline
              </span>
            </Link>
            <nav className="flex flex-wrap items-center gap-1">
              {navItems.map((item) => {
                const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`rounded px-3 py-1.5 text-sm font-medium transition-colors ${
                      active
                        ? "bg-teal-50 text-teal-800"
                        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    }`}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>
          <div className="flex items-center gap-4">
            <div className="text-right text-xs">
              <div className="font-semibold text-slate-900">{user.full_name}</div>
              <div className="text-slate-500">
                {user.role} · {user.department}
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                logout();
                router.push("/login");
              }}
              className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Sign out
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">{children}</main>
    </div>
  );
}
