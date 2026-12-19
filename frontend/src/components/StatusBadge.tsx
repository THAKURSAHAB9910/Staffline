import type { CredentialStatus, EmploymentStatus, ReadinessState } from "@/lib/types";

const STYLES: Record<string, string> = {
  VERIFIED: "bg-emerald-50 text-emerald-800 border-emerald-200",
  READY: "bg-emerald-50 text-emerald-800 border-emerald-200",
  ACTIVE: "bg-emerald-50 text-emerald-800 border-emerald-200",
  PENDING: "bg-amber-50 text-amber-800 border-amber-200",
  UNDER_REVIEW: "bg-sky-50 text-sky-800 border-sky-200",
  ON_LEAVE: "bg-sky-50 text-sky-800 border-sky-200",
  REJECTED: "bg-rose-50 text-rose-800 border-rose-200",
  EXPIRED: "bg-orange-50 text-orange-800 border-orange-200",
  ACTION_REQUIRED: "bg-amber-50 text-amber-900 border-amber-300",
  MISSING: "bg-slate-100 text-slate-700 border-slate-300",
  SUSPENDED: "bg-rose-50 text-rose-800 border-rose-200",
  TERMINATED: "bg-slate-200 text-slate-700 border-slate-300",
};

export function StatusBadge({
  status,
}: {
  status: CredentialStatus | ReadinessState | EmploymentStatus | "READY" | "ACTION_REQUIRED";
}) {
  const cls = STYLES[status] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span
      className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-semibold tracking-wide ${cls}`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}
