import type { StaffReadiness } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

export function ReadinessPanel({ readiness }: { readiness: StaffReadiness }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Credential Readiness Overview</h2>
          <p className="mt-1 text-sm text-slate-600">
            Evaluated using server-side dates as of{" "}
            <span className="font-mono text-slate-800">{readiness.as_of_date}</span>.{" "}
            {readiness.verified_required_count} of {readiness.total_required_count} required
            credentials verified.
          </p>
        </div>
        <StatusBadge status={readiness.overall_status} />
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs font-medium text-slate-500">Verified Required</div>
          <div className="mt-1 text-xl font-semibold tabular-nums text-emerald-700">
            {readiness.verified_required_count}/{readiness.total_required_count}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs font-medium text-slate-500">Pending / Review</div>
          <div className="mt-1 text-xl font-semibold tabular-nums text-amber-700">
            {readiness.pending_count}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs font-medium text-slate-500">Rejected</div>
          <div className="mt-1 text-xl font-semibold tabular-nums text-rose-700">
            {readiness.rejected_count}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs font-medium text-slate-500">Expired</div>
          <div className="mt-1 text-xl font-semibold tabular-nums text-orange-700">
            {readiness.expired_count}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs font-medium text-slate-500">Missing Evidence</div>
          <div className="mt-1 text-xl font-semibold tabular-nums text-slate-700">
            {readiness.missing_count}
          </div>
        </div>
      </div>

      {readiness.attention_items.length > 0 && (
        <div className="mt-5">
          <h3 className="text-sm font-semibold text-slate-800">Items Requiring Attention</h3>
          <ul className="mt-2 divide-y divide-slate-100 rounded border border-amber-200 bg-amber-50/40">
            {readiness.attention_items.map((item) => (
              <li
                key={item.credential_type_id}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-sm"
              >
                <div>
                  <span className="font-medium text-slate-900">{item.credential_type_name}</span>
                  <span className="ml-2 text-xs text-slate-500">({item.category})</span>
                  <p className="text-xs text-slate-700">{item.reason}</p>
                </div>
                <StatusBadge status={item.state} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
