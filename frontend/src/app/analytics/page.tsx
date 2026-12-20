"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "../../components/AppShell";
import { useAuth } from "../../components/AuthProvider";
import { ApiError, api } from "../../lib/api";
import type {
  AnalyticsOverview,
  DataImportJob,
  DimStaffHistoryRow,
  EtlRun,
  GoogleFormApplyResult,
  GoogleFormPreview,
  GoogleFormPreviewRow,
  WhatIfScenarioType,
  WhatIfSimulationResponse,
} from "../../lib/types";

function formatRate(val: number | null): string {
  if (val === null) return "No data";
  return `${Math.round(val * 100)}%`;
}

const MAX_CSV_UPLOAD_BYTES = 10 * 1024 * 1024;
const MAX_SAFE_ROWS = 5000;
const WIDE_COL_KEEP_LIMIT = 30;

function parseDelimitedLine(line: string, sep: string): string[] {
  const out: string[] = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === sep && !inQuotes) {
      out.push(cur);
      cur = "";
    } else {
      cur += ch;
    }
  }
  out.push(cur);
  return out;
}

function escapeCsvCell(val: string): string {
  if (/[",\r\n]/.test(val)) {
    return `"${val.replace(/"/g, '""')}"`;
  }
  return val;
}

async function compactLargeDelimitedFile(file: File): Promise<File> {
  const reader = file.stream().getReader();
  const decoder = new TextDecoder("utf-8", { fatal: false });
  let buffer = "";
  let headerCols: string[] | null = null;
  let keepIndices: number[] | null = null;
  let sep = ",";
  const outLines: string[] = [];
  let dataCount = 0;
  let doneReading = false;

  const pushLine = (rawLine: string) => {
    const trimmed = rawLine.replace(/\r$/, "");
    if (!trimmed.trim()) return;
    if (headerCols === null) {
      const tabCnt = (trimmed.match(/\t/g) || []).length;
      const semiCnt = (trimmed.match(/;/g) || []).length;
      const commaCnt = (trimmed.match(/,/g) || []).length;
      if (tabCnt > commaCnt && tabCnt >= semiCnt) sep = "\t";
      else if (semiCnt > commaCnt) sep = ";";

      headerCols = parseDelimitedLine(trimmed, sep);
      if (headerCols.length > WIDE_COL_KEEP_LIMIT) {
        const picked = new Set<number>();
        const priorityRe =
          /(email|name|staff|code|fips|cnty|county|state|st_|dept|unit|role|title|prov|hpsa|discipline|cred|note)/i;
        headerCols.forEach((h, i) => {
          if (priorityRe.test(h) && picked.size < WIDE_COL_KEEP_LIMIT) picked.add(i);
        });
        for (let i = 0; i < headerCols.length && picked.size < WIDE_COL_KEEP_LIMIT; i += 1) {
          picked.add(i);
        }
        keepIndices = Array.from(picked).sort((a, b) => a - b);
      }
      const colsToWrite = keepIndices ? keepIndices.map((idx) => headerCols![idx]) : headerCols;
      outLines.push(colsToWrite.map(escapeCsvCell).join(","));
      return;
    }

    if (dataCount >= MAX_SAFE_ROWS) {
      doneReading = true;
      return;
    }
    if (keepIndices) {
      const rowCols = parseDelimitedLine(trimmed, sep);
      outLines.push(keepIndices.map((idx) => escapeCsvCell(rowCols[idx] ?? "")).join(","));
    } else if (sep !== ",") {
      const rowCols = parseDelimitedLine(trimmed, sep);
      outLines.push(rowCols.map(escapeCsvCell).join(","));
    } else {
      outLines.push(trimmed);
    }
    dataCount += 1;
  };

  while (!doneReading) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let nlIdx = buffer.indexOf("\n");
    while (nlIdx !== -1 && !doneReading) {
      pushLine(buffer.slice(0, nlIdx));
      buffer = buffer.slice(nlIdx + 1);
      nlIdx = buffer.indexOf("\n");
    }
  }
  await reader.cancel().catch(() => undefined);
  buffer += decoder.decode();
  if (!doneReading && buffer.trim()) {
    pushLine(buffer);
  }
  if (dataCount === 0) {
    throw new Error("Could not extract any data rows from the uploaded file.");
  }
  return new File([outLines.join("\n") + "\n"], `compacted_${file.name}`, { type: "text/csv" });
}

export default function AnalyticsPage() {
  const { user } = useAuth();
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [historyRows, setHistoryRows] = useState<DimStaffHistoryRow[]>([]);
  const [etlRuns, setEtlRuns] = useState<EtlRun[]>([]);
  const [importJobs, setImportJobs] = useState<DataImportJob[]>([]);

  const [department, setDepartment] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [etlBusy, setEtlBusy] = useState(false);
  const [etlNotice, setEtlNotice] = useState<string | null>(null);

  const [datasetType, setDatasetType] = useState<"STAFF_PROFILES" | "SHIFTS">("STAFF_PROFILES");
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState("");
  const [importResult, setImportResult] = useState<DataImportJob | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const [importBusy, setImportBusy] = useState(false);

  const [gformFile, setGformFile] = useState<File | null>(null);
  const [gformPreview, setGformPreview] = useState<GoogleFormPreview | null>(null);
  const [gformRows, setGformRows] = useState<GoogleFormPreviewRow[]>([]);
  const [gformSkipRows, setGformSkipRows] = useState<Record<number, boolean>>({});
  const [gformApplyRes, setGformApplyRes] = useState<GoogleFormApplyResult | null>(null);
  const [gformError, setGformError] = useState<string | null>(null);
  const [gformBusy, setGformBusy] = useState(false);

  const [simScenario, setSimScenario] = useState<WhatIfScenarioType>("STAFF_UNAVAILABLE");
  const [simBusy, setSimBusy] = useState(false);
  const [simResult, setSimResult] = useState<WhatIfSimulationResponse | null>(null);

  const loadAnalytics = useCallback(async () => {
    if (!user || user.role === "STAFF") {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const params: { department?: string; start_date?: string; end_date?: string } = {};
      if (user.role === "ADMIN" && department.trim()) params.department = department.trim();
      if (startDate) params.start_date = startDate;
      if (endDate) params.end_date = endDate;

      const [ov, hist, runs] = await Promise.all([
        api.getAnalyticsOverview(params),
        api.listStaffHistory(user.role === "ADMIN" && department.trim() ? department.trim() : undefined),
        api.listEtlRuns(),
      ]);
      setOverview(ov);
      setHistoryRows(hist);
      setEtlRuns(runs);
      if (!startDate) setStartDate(ov.start_date);
      if (!endDate) setEndDate(ov.end_date);

      if (user.role === "ADMIN") {
        const jobs = await api.listImportJobs();
        setImportJobs(jobs);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load workforce analytics.");
    } finally {
      setLoading(false);
    }
  }, [user, department, startDate, endDate]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  async function handleRunEtl() {
    if (!startDate || !endDate || etlBusy) return;
    setEtlBusy(true);
    setEtlNotice(null);
    setError(null);
    try {
      const run = await api.triggerEtlRun({ start_date: startDate, end_date: endDate });
      setEtlNotice(`ETL run ${run.run_uid.slice(0, 8)} finished with status ${run.status} (${run.rows_loaded} snapshots).`);
      await loadAnalytics();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to execute ETL.");
    } finally {
      setEtlBusy(false);
    }
  }

  async function handleImport(mode: "preview" | "apply") {
    if (!csvFile || importBusy) return;
    setImportError(null);
    setError(null);
    if (csvFile.size > MAX_CSV_UPLOAD_BYTES) {
      const sizeMb = (csvFile.size / (1024 * 1024)).toFixed(1);
      setImportError(
        `File '${csvFile.name}' (${sizeMb} MB) exceeds the 10 MB / 5,000-row upload limit. Use Flexible CSV Ingestion below to extract a safe sample or split the CSV before importing.`
      );
      return;
    }
    setImportBusy(true);
    try {
      const job =
        mode === "preview"
          ? await api.previewCsvImport({
              dataset_type: datasetType,
              file: csvFile,
              idempotency_key: idempotencyKey.trim() || undefined,
            })
          : await api.applyCsvImport({
              dataset_type: datasetType,
              file: csvFile,
              idempotency_key: idempotencyKey.trim() || undefined,
            });
      setImportResult(job);
      await loadAnalytics();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "CSV import failed.";
      setImportError(msg);
      setError(msg);
    } finally {
      setImportBusy(false);
    }
  }

  async function runGformPreviewWithFile(targetFile: File) {
    setGformBusy(true);
    setError(null);
    setGformError(null);
    setGformApplyRes(null);
    try {
      const prev = await api.previewGoogleFormCsv({ file: targetFile });
      setGformPreview(prev);
      setGformRows(prev.rows);
      setGformSkipRows({});
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "CSV preview failed.";
      setGformError(msg);
      setError(msg);
    } finally {
      setGformBusy(false);
    }
  }

  async function handleGformPreview() {
    if (!gformFile || gformBusy) return;
    let targetFile = gformFile;
    if (targetFile.size > MAX_CSV_UPLOAD_BYTES) {
      const lowerName = targetFile.name.toLowerCase();
      if (lowerName.endsWith(".xlsx") || lowerName.endsWith(".json") || lowerName.endsWith(".ndjson")) {
        const sizeMb = (targetFile.size / (1024 * 1024)).toFixed(1);
        setGformError(
          `File '${targetFile.name}' (${sizeMb} MB) exceeds the 10 MB limit for Excel/JSON uploads. Please keep .xlsx/.json files under 10 MB and 5,000 rows.`
        );
        return;
      }
      setGformBusy(true);
      setGformError(null);
      try {
        targetFile = await compactLargeDelimitedFile(targetFile);
        if (targetFile.size > MAX_CSV_UPLOAD_BYTES) {
          setGformError(
            `Even after selecting key columns and up to ${MAX_SAFE_ROWS} rows, '${gformFile.name}' still exceeded 10 MB. Split into smaller batches.`
          );
          setGformBusy(false);
          return;
        }
        setGformFile(targetFile);
      } catch (err) {
        setGformError(err instanceof Error ? err.message : "Failed to stream oversized CSV file.");
        setGformBusy(false);
        return;
      }
    }
    await runGformPreviewWithFile(targetFile);
  }

  async function handleGformApply() {
    if (!gformFile || gformBusy) return;
    setGformBusy(true);
    setError(null);
    setGformError(null);
    try {
      const overrides = gformRows.map((r) => ({
        row_number: r.row_number,
        category: r.category,
        department: r.department,
        job_role: r.job_role,
        assigned_credentials: r.assigned_credentials,
        skip: Boolean(gformSkipRows[r.row_number]),
      }));
      const res = await api.applyGoogleFormCsv({ file: gformFile, overrides });
      setGformApplyRes(res);
      await loadAnalytics();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "CSV apply failed.";
      setGformError(msg);
      setError(msg);
    } finally {
      setGformBusy(false);
    }
  }

  if (user?.role === "STAFF") {
    return (
      <AppShell>
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
          Workforce analytics and department reporting are restricted to managers and administrators.
        </div>
      </AppShell>
    );
  }

  const maxHours = overview?.daily_series.reduce(
    (m, pt) => Math.max(m, pt.scheduled_hours, pt.recorded_hours),
    1
  ) ?? 1;

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">
              Workforce Analytics & Data Engineering
            </h1>
            <p className="text-sm text-slate-600">
              Department-scoped analytical snapshots (ETL), live operational counts, and SCD Type 2
              staff dimension history.
            </p>
          </div>
          {overview && (
            <div className="rounded border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600">
              <div>
                Data freshness:{" "}
                <strong className="text-slate-900">
                  {overview.last_etl_run_at
                    ? new Date(overview.last_etl_run_at).toLocaleString()
                    : "No ETL runs recorded"}
                </strong>
              </div>
              <div>
                ETL status:{" "}
                <strong className="text-slate-900">{overview.last_etl_status ?? "N/A"}</strong>
              </div>
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadAnalytics();
          }}
          className="flex flex-wrap items-end gap-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
        >
          {user?.role === "ADMIN" ? (
            <div>
              <label htmlFor="analytics-dept" className="block text-xs font-medium text-slate-700">
                Department (optional)
              </label>
              <input
                id="analytics-dept"
                type="text"
                value={department}
                onChange={(e) => setDepartment(e.target.value)}
                placeholder="All departments"
                className="mt-1 rounded border border-slate-300 px-3 py-1.5 text-sm text-slate-900"
              />
            </div>
          ) : (
            <div>
              <span className="block text-xs font-medium text-slate-700">Department Scope</span>
              <span className="mt-1 inline-block rounded bg-slate-100 px-3 py-1.5 text-sm font-medium text-slate-800">
                {user?.department}
              </span>
            </div>
          )}
          <div>
            <label htmlFor="analytics-start" className="block text-xs font-medium text-slate-700">
              Start Date
            </label>
            <input
              id="analytics-start"
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="mt-1 rounded border border-slate-300 px-3 py-1.5 text-sm text-slate-900"
            />
          </div>
          <div>
            <label htmlFor="analytics-end" className="block text-xs font-medium text-slate-700">
              End Date
            </label>
            <input
              id="analytics-end"
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="mt-1 rounded border border-slate-300 px-3 py-1.5 text-sm text-slate-900"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="rounded bg-teal-700 px-4 py-1.5 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-50"
          >
            Apply Filters
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() =>
              api.downloadAnalyticsCsv({
                department: user?.role === "ADMIN" && department.trim() ? department.trim() : undefined,
                start_date: startDate || undefined,
                end_date: endDate || undefined,
              })
            }
            className="rounded border border-slate-300 bg-white px-4 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Export CSV
          </button>
          {user?.role === "ADMIN" && (
            <button
              type="button"
              disabled={etlBusy || !startDate || !endDate}
              onClick={handleRunEtl}
              className="rounded border border-teal-700 bg-white px-4 py-1.5 text-sm font-medium text-teal-800 hover:bg-teal-50 disabled:opacity-50"
            >
              {etlBusy ? "Running ETL..." : "Run Workforce ETL"}
            </button>
          )}
        </form>

        {etlNotice && (
          <div role="status" className="rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
            {etlNotice}
          </div>
        )}

        {error && (
          <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
            {error}
          </div>
        )}

        {loading || !overview ? (
          <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Loading workforce analytics...
          </div>
        ) : (
          <div className="space-y-6">
            <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                <div className="text-xs font-medium uppercase text-slate-500">
                  Live Operational: Active Staff
                </div>
                <div className="mt-1 text-2xl font-semibold text-slate-900">
                  {overview.live_active_staff_count}
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  Pending approvals (live): {overview.live_pending_approvals_count}
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                <div className="text-xs font-medium uppercase text-slate-500">
                  Leave Entitlements (Current Year)
                </div>
                <div className="mt-1 text-2xl font-semibold text-slate-900">
                  {overview.configured_entitlements_count} configured
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  Unconfigured staff: {overview.unconfigured_entitlement_staff_count}
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                <div className="text-xs font-medium uppercase text-slate-500">
                  ETL: Scheduled vs Recorded Hours
                </div>
                <div className="mt-1 text-2xl font-semibold text-slate-900">
                  {overview.total_scheduled_hours}h / {overview.total_recorded_hours}h
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  Overtime indicator: {overview.total_overtime_indicator_hours}h (non-payroll)
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                <div className="text-xs font-medium uppercase text-slate-500">
                  ETL: Coverage & Readiness
                </div>
                <div className="mt-1 text-2xl font-semibold text-slate-900">
                  {formatRate(overview.shift_coverage_rate)} /{" "}
                  {formatRate(overview.credential_readiness_rate)}
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  Avg approval turnaround:{" "}
                  {overview.avg_approval_turnaround_hours !== null
                    ? `${overview.avg_approval_turnaround_hours}h`
                    : "No data"}
                </div>
              </div>
            </section>

            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Historical Daily Trend (Scheduled vs Recorded Hours)
              </h2>
              {!overview.has_historical_data ? (
                <p className="mt-3 text-sm text-slate-500">
                  No historical ETL snapshots found for this date window. Run Workforce ETL to
                  populate daily snapshots.
                </p>
              ) : (
                <div className="mt-4 space-y-2">
                  {overview.daily_series.map((pt) => (
                    <div
                      key={`${pt.snapshot_date}-${pt.department}`}
                      className="grid grid-cols-12 items-center gap-2 text-xs"
                    >
                      <div className="col-span-3 font-mono text-slate-700">
                        {pt.snapshot_date} · {pt.department}
                      </div>
                      <div className="col-span-7 space-y-1">
                        <div className="flex items-center gap-2">
                          <div
                            className="h-2.5 rounded bg-teal-600"
                            style={{ width: `${Math.min(100, (pt.scheduled_hours / maxHours) * 100)}%` }}
                          />
                          <span className="text-slate-600">{pt.scheduled_hours}h sched</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <div
                            className="h-2.5 rounded bg-slate-600"
                            style={{ width: `${Math.min(100, (pt.recorded_hours / maxHours) * 100)}%` }}
                          />
                          <span className="text-slate-600">{pt.recorded_hours}h rec</span>
                        </div>
                      </div>
                      <div className="col-span-2 text-right text-slate-600">
                        {pt.ready_staff_count}/{pt.active_staff_count} ready
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">Metric Definitions</h2>
              <dl className="mt-3 grid gap-3 text-xs sm:grid-cols-2">
                {Object.entries(overview.metric_definitions).map(([k, desc]) => (
                  <div key={k} className="rounded border border-slate-100 bg-slate-50 p-3">
                    <dt className="font-mono font-semibold text-slate-800">{k}</dt>
                    <dd className="mt-1 text-slate-600">{desc}</dd>
                  </div>
                ))}
              </dl>
            </section>

            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">
                    What-If Workforce Simulator
                  </h2>
                  <p className="mt-1 text-xs text-slate-600">
                    Test hypothetical staffing, leave, or credential scenarios without modifying
                    production data.
                  </p>
                </div>
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">
                  Read-only isolated simulation
                </span>
              </div>
              <div className="mt-4 flex flex-wrap items-end gap-3">
                <div>
                  <label htmlFor="sim-scenario" className="block text-xs font-medium text-slate-700">
                    Scenario Type
                  </label>
                  <select
                    id="sim-scenario"
                    value={simScenario}
                    onChange={(e) => setSimScenario(e.target.value as WhatIfScenarioType)}
                    className="mt-1 rounded border border-slate-300 px-3 py-1.5 text-sm"
                  >
                    <option value="STAFF_UNAVAILABLE">Staff Member Unavailable</option>
                    <option value="CONCURRENT_LEAVE">Concurrent Leave Request</option>
                    <option value="CREDENTIAL_EXPIRED">Credential Expiration Impact</option>
                    <option value="SHIFT_TIME_CHANGE">Shift Time Change</option>
                    <option value="CAPACITY_REDUCTION">Department Capacity Reduction</option>
                  </select>
                </div>
                <button
                  type="button"
                  disabled={simBusy}
                  onClick={async () => {
                    setSimBusy(true);
                    setError(null);
                    try {
                      const res = await api.runWhatIfSimulation({
                        scenario_type: simScenario,
                        department:
                          user?.role === "ADMIN" && department.trim()
                            ? department.trim()
                            : undefined,
                        start_date: startDate || undefined,
                        end_date: endDate || undefined,
                      });
                      setSimResult(res);
                    } catch (err) {
                      setError(
                        err instanceof ApiError ? err.message : "What-If simulation failed."
                      );
                    } finally {
                      setSimBusy(false);
                    }
                  }}
                  className="rounded bg-teal-700 px-4 py-1.5 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-50"
                >
                  {simBusy ? "Simulating..." : "Run Simulation"}
                </button>
              </div>
              {simResult && (
                <div className="mt-4 space-y-3 rounded border border-slate-200 bg-slate-50 p-4 text-xs">
                  <div className="flex flex-wrap gap-6">
                    <div>
                      <span className="text-slate-500">Before Readiness:</span>{" "}
                      <strong className="text-slate-900">
                        {simResult.before_summary.readiness_score}/100
                      </strong>{" "}
                      ({simResult.before_summary.covered_ready_shifts}/
                      {simResult.before_summary.total_shifts} covered)
                    </div>
                    <div>
                      <span className="text-slate-500">Projected After:</span>{" "}
                      <strong className="text-amber-800">
                        {simResult.after_summary.projected_readiness_score}/100
                      </strong>{" "}
                      ({simResult.after_summary.impacted_shifts_count} impacted shifts)
                    </div>
                  </div>
                  {simResult.conflicts.length > 0 && (
                    <ul className="list-disc pl-4 text-rose-700">
                      {simResult.conflicts.slice(0, 5).map((c, idx) => (
                        <li key={idx}>{c}</li>
                      ))}
                    </ul>
                  )}
                  {simResult.feasible_alternatives.length > 0 && (
                    <div>
                      <div className="font-semibold text-slate-800">Feasible Alternatives:</div>
                      <ul className="mt-1 list-disc pl-4 text-emerald-800">
                        {simResult.feasible_alternatives.slice(0, 4).map((a, idx) => (
                          <li key={idx}>
                            Shift #{a.shift_id} ({a.shift_date}) → {a.candidate_name} (
                            {a.candidate_staff_code}): {a.reason}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </section>

            {user?.role === "ADMIN" && (
              <section className="grid gap-6 lg:grid-cols-2">
                <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                  <h2 className="text-base font-semibold text-slate-900">
                    Controlled CSV Data Ingestion
                  </h2>
                  <p className="mt-1 text-xs text-slate-500">
                    Preview validates against Pydantic data contracts before applying changes.
                  </p>
                  <div className="mt-4 space-y-3">
                    <div>
                      <label htmlFor="csv-dataset" className="block text-xs font-medium text-slate-700">
                        Dataset Contract
                      </label>
                      <select
                        id="csv-dataset"
                        value={datasetType}
                        onChange={(e) =>
                          setDatasetType(e.target.value as "STAFF_PROFILES" | "SHIFTS")
                        }
                        className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                      >
                        <option value="STAFF_PROFILES">Staff Profiles (STAFF_PROFILES)</option>
                        <option value="SHIFTS">Scheduled Shifts (SHIFTS)</option>
                      </select>
                    </div>
                    <div>
                      <label htmlFor="csv-idem" className="block text-xs font-medium text-slate-700">
                        Idempotency Key (optional)
                      </label>
                      <input
                        id="csv-idem"
                        type="text"
                        value={idempotencyKey}
                        onChange={(e) => setIdempotencyKey(e.target.value)}
                        placeholder="e.g. import-2026-12-batch-1"
                        className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label htmlFor="csv-file" className="block text-xs font-medium text-slate-700">
                        CSV File
                      </label>
                      <input
                        id="csv-file"
                        type="file"
                        accept=".csv,text/csv"
                        onChange={(e) => {
                          setCsvFile(e.target.files?.[0] ?? null);
                          setImportError(null);
                          setImportResult(null);
                        }}
                        className="mt-1 block w-full text-xs text-slate-600"
                      />
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={!csvFile || importBusy}
                        onClick={() => handleImport("preview")}
                        className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        {importBusy ? "Working..." : "Preview Import"}
                      </button>
                      <button
                        type="button"
                        disabled={!csvFile || importBusy}
                        onClick={() => handleImport("apply")}
                        className="rounded bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800 disabled:opacity-50"
                      >
                        {importBusy ? "Working..." : "Apply Import"}
                      </button>
                    </div>
                  </div>
                  {importError && (
                    <div
                      role="alert"
                      className="mt-3 rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"
                    >
                      {importError}
                    </div>
                  )}
                  {importResult && (
                    <div className="mt-4 rounded border border-slate-200 bg-slate-50 p-3 text-xs">
                      <div className="font-semibold text-slate-800">
                        {importResult.status} · {importResult.valid_rows} valid /{" "}
                        {importResult.invalid_rows} invalid / {importResult.inserted_rows} inserted
                      </div>
                      {importResult.errors.length > 0 && (
                        <ul className="mt-2 list-disc pl-4 text-rose-700">
                          {importResult.errors.slice(0, 5).map((e, i) => (
                            <li key={i}>
                              Row {e.row}: {e.error}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                  {importJobs.length > 0 && (
                    <div className="mt-4 text-xs text-slate-600">
                      Recent imports: {importJobs.slice(0, 3).map((j) => `${j.filename} (${j.status})`).join(", ")}
                    </div>
                  )}
                </div>

                <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                  <h2 className="text-base font-semibold text-slate-900">
                    Recent ETL Runs & SCD2 Dimension History
                  </h2>
                  <div className="mt-3 space-y-2 text-xs">
                    {etlRuns.slice(0, 4).map((r) => (
                      <div
                        key={r.run_uid}
                        className="flex items-center justify-between rounded border border-slate-100 bg-slate-50 p-2"
                      >
                        <span className="font-mono">{r.run_uid.slice(0, 8)}</span>
                        <span>
                          {r.start_date} → {r.end_date}
                        </span>
                        <span className="font-semibold">{r.status}</span>
                        <span>{r.rows_loaded} rows</span>
                      </div>
                    ))}
                  </div>
                  <h3 className="mt-4 text-xs font-semibold uppercase text-slate-500">
                    SCD Type 2 Staff History ({historyRows.length} records)
                  </h3>
                  <div className="mt-2 max-h-48 overflow-y-auto text-xs">
                    <table className="w-full text-left">
                      <thead className="border-b border-slate-200 text-slate-500">
                        <tr>
                          <th className="py-1">Code</th>
                          <th className="py-1">Dept</th>
                          <th className="py-1">Role</th>
                          <th className="py-1">Current</th>
                        </tr>
                      </thead>
                      <tbody>
                        {historyRows.slice(0, 15).map((h) => (
                          <tr key={h.history_id} className="border-b border-slate-100">
                            <td className="py-1 font-mono">{h.staff_code}</td>
                            <td className="py-1">{h.department}</td>
                            <td className="py-1">{h.job_role}</td>
                            <td className="py-1">{h.is_current ? "Yes" : "Historical"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </section>
            )}

            {user?.role === "ADMIN" && (
              <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-base font-semibold text-slate-900">
                  Flexible Data Ingestion — Auto-Categorization & Task Assignment
                </h2>
                <p className="mt-1 text-xs text-slate-600">
                  Upload any file format (CSV, TSV, TXT, Excel .xlsx, or JSON; up to 5,000 rows).
                  Large wide CSV files (such as multi-thousand-column HRSA exports) are
                  automatically compacted in-browser up to 5,000 rows so they preview and apply
                  cleanly.
                </p>

                <div className="mt-4 flex flex-wrap items-end gap-4">
                  <div>
                    <label htmlFor="gform-file" className="block text-xs font-medium text-slate-700">
                      Data File (CSV, TSV, TXT, XLSX, JSON · Up to 5,000 rows)
                    </label>
                    <input
                      id="gform-file"
                      type="file"
                      accept=".csv,.tsv,.txt,.json,.ndjson,.xlsx,text/csv,text/tab-separated-values,text/plain,application/json,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                      onChange={(e) => {
                        setGformFile(e.target.files?.[0] ?? null);
                        setGformPreview(null);
                        setGformApplyRes(null);
                        setGformError(null);
                      }}
                      className="mt-1 block text-xs text-slate-600"
                    />
                  </div>
                  <button
                    type="button"
                    disabled={!gformFile || gformBusy}
                    onClick={handleGformPreview}
                    className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    {gformBusy ? "Processing..." : "Preview & Categorize"}
                  </button>
                  {gformPreview && (
                    <button
                      type="button"
                      disabled={!gformFile || gformBusy || gformPreview.valid_rows === 0}
                      onClick={handleGformApply}
                      className="rounded bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800 disabled:opacity-50"
                    >
                      {gformBusy ? "Applying..." : "Apply Categorized Assignments"}
                    </button>
                  )}
                  <Link
                    href="/staff"
                    className="rounded border border-teal-300 bg-teal-50 px-3 py-1.5 text-xs font-semibold text-teal-800 hover:bg-teal-100"
                  >
                    Add / Edit Staff Manually
                  </Link>
                </div>

                {gformError && (
                  <div
                    role="alert"
                    className="mt-3 rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"
                  >
                    {gformError}
                  </div>
                )}

                {gformPreview && gformPreview.valid_rows === 0 && (
                  <div
                    role="alert"
                    className="mt-3 rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900"
                  >
                    All {gformPreview.total_rows} row(s) were marked invalid (missing recognizable
                    email/name or HRSA/CMS county/facility columns). Fix or extract a valid CSV
                    before applying.
                  </div>
                )}

                {gformApplyRes && (
                  <div
                    role="status"
                    className="mt-4 rounded border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900"
                  >
                    Applied Google Form import: <strong>{gformApplyRes.new_staff_created}</strong>{" "}
                    new staff created, <strong>{gformApplyRes.existing_staff_updated}</strong>{" "}
                    existing staff updated, <strong>{gformApplyRes.credentials_assigned}</strong>{" "}
                    non-existing credentials assigned ({gformApplyRes.skipped_rows} skipped).
                  </div>
                )}

                {gformPreview && (
                  <div className="mt-4 space-y-3">
                    <div className="flex flex-wrap gap-2 text-xs">
                      {Object.entries(gformPreview.category_summary).map(([cat, count]) => (
                        <span
                          key={cat}
                          className="rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-700"
                        >
                          {cat}: {count}
                        </span>
                      ))}
                    </div>

                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 text-slate-500">
                          <tr>
                            <th className="py-2 pr-2">Row</th>
                            <th className="py-2 pr-2">Applicant / Staff</th>
                            <th className="py-2 pr-2">Category</th>
                            <th className="py-2 pr-2">Department (Editable)</th>
                            <th className="py-2 pr-2">Role (Editable)</th>
                            <th className="py-2 pr-2">Auto-Assigned Missing Credentials (Editable)</th>
                            <th className="py-2">Skip</th>
                          </tr>
                        </thead>
                        <tbody>
                          {gformRows.slice(0, 200).map((row, idx) => (
                            <tr key={row.row_number} className="border-b border-slate-100">
                              <td className="py-2 pr-2 font-mono">{row.row_number}</td>
                              <td className="py-2 pr-2">
                                <div className="font-medium text-slate-900">
                                  {row.full_name || "(missing)"}
                                </div>
                                <div className="text-slate-500">{row.work_email}</div>
                                {row.error && <div className="text-rose-700">{row.error}</div>}
                              </td>
                              <td className="py-2 pr-2">
                                <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px]">
                                  {row.category}
                                </span>
                              </td>
                              <td className="py-2 pr-2">
                                <input
                                  type="text"
                                  value={row.department}
                                  disabled={!row.valid}
                                  onChange={(e) => {
                                    const next = [...gformRows];
                                    next[idx] = { ...row, department: e.target.value };
                                    setGformRows(next);
                                  }}
                                  className="w-28 rounded border border-slate-300 px-2 py-1 text-xs"
                                />
                              </td>
                              <td className="py-2 pr-2">
                                <input
                                  type="text"
                                  value={row.job_role}
                                  disabled={!row.valid}
                                  onChange={(e) => {
                                    const next = [...gformRows];
                                    next[idx] = { ...row, job_role: e.target.value };
                                    setGformRows(next);
                                  }}
                                  className="w-32 rounded border border-slate-300 px-2 py-1 text-xs"
                                />
                              </td>
                              <td className="py-2 pr-2">
                                <input
                                  type="text"
                                  value={row.assigned_credentials.join(", ")}
                                  disabled={!row.valid}
                                  onChange={(e) => {
                                    const codes = e.target.value
                                      .split(",")
                                      .map((s) => s.trim().toUpperCase())
                                      .filter(Boolean);
                                    const next = [...gformRows];
                                    next[idx] = { ...row, assigned_credentials: codes };
                                    setGformRows(next);
                                  }}
                                  className="w-44 rounded border border-slate-300 px-2 py-1 font-mono text-xs"
                                />
                              </td>
                              <td className="py-2">
                                <input
                                  type="checkbox"
                                  checked={Boolean(gformSkipRows[row.row_number])}
                                  onChange={(e) =>
                                    setGformSkipRows({
                                      ...gformSkipRows,
                                      [row.row_number]: e.target.checked,
                                    })
                                  }
                                />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      {gformRows.length > 200 && (
                        <p className="mt-2 text-xs text-slate-500">
                          Showing first 200 of {gformRows.length} rows in preview table; all valid
                          rows will be processed on apply.
                        </p>
                      )}
                    </div>
                  </div>
                )}
              </section>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}
