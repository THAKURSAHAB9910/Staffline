"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { ApiError, api } from "@/lib/api";
import type {
  PolicyDocument,
  PolicyProviderStatus,
  PolicyQueryResponse,
  PolicySourceType,
  PolicyVisibilityScope,
} from "@/lib/types";

export default function PoliciesPage() {
  const { user } = useAuth();
  const [policies, setPolicies] = useState<PolicyDocument[]>([]);
  const [providerStatus, setProviderStatus] = useState<PolicyProviderStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  // Search / Q&A state
  const [query, setQuery] = useState("");
  const [querying, setQuerying] = useState(false);
  const [answerResult, setAnswerResult] = useState<PolicyQueryResponse | null>(null);

  // Admin registration state
  const [showRegister, setShowRegister] = useState(false);
  const [regForm, setRegForm] = useState({
    code: "",
    title: "",
    category: "Infection Control",
    description: "",
    visibility_scope: "ALL_STAFF" as PolicyVisibilityScope,
    department: "",
    source_type: "INTERNAL_IMPORTED" as PolicySourceType,
    source_attribution: "",
    license_info: "",
  });

  const loadPolicies = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const [data, pStatus] = await Promise.all([
        api.listPolicies(user.role === "ADMIN"),
        user.role === "ADMIN" ? api.getPolicyProviderStatus() : Promise.resolve(null),
      ]);
      setPolicies(data);
      setProviderStatus(pStatus);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load policies.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    loadPolicies();
  }, [loadPolicies]);

  async function handleQuery(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setError(null);
    setQuerying(true);
    try {
      const res = await api.queryPolicies(query.trim(), 4);
      setAnswerResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Policy query failed.");
    } finally {
      setQuerying(false);
    }
  }

  async function handleRegisterPolicy(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setActionMsg(null);
    try {
      await api.registerPolicy({
        code: regForm.code.trim().toUpperCase(),
        title: regForm.title.trim(),
        category: regForm.category.trim(),
        description: regForm.description.trim(),
        visibility_scope: regForm.visibility_scope,
        department: regForm.department.trim() || null,
        source_type: regForm.source_type,
        source_attribution: regForm.source_attribution.trim() || null,
        license_info: regForm.license_info.trim() || null,
      });
      setShowRegister(false);
      setRegForm({
        code: "",
        title: "",
        category: "Infection Control",
        description: "",
        visibility_scope: "ALL_STAFF",
        department: "",
        source_type: "INTERNAL_IMPORTED",
        source_attribution: "",
        license_info: "",
      });
      setActionMsg("Policy document registered.");
      await loadPolicies();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to register policy.");
    }
  }

  async function handleUploadVersion(docId: number, file: File) {
    setError(null);
    setActionMsg(null);
    try {
      const ver = await api.uploadPolicyVersion(docId, file);
      setActionMsg(
        `Uploaded version v${ver.version_number} (${ver.processing_status}, ${ver.chunk_count} chunks).`
      );
      await loadPolicies();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to upload policy version.");
    }
  }

  async function handleArchive(versionId: number) {
    setError(null);
    setActionMsg(null);
    try {
      await api.archivePolicyVersion(versionId);
      setActionMsg("Policy version archived.");
      await loadPolicies();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to archive version.");
    }
  }

  async function handleReprocess(versionId: number) {
    setError(null);
    setActionMsg(null);
    try {
      const ver = await api.reprocessPolicyVersion(versionId);
      setActionMsg(
        `Reprocessed v${ver.version_number}: ${ver.processing_status} (${ver.chunk_count} chunks).`
      );
      await loadPolicies();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to reprocess version.");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Policy Intelligence</h1>
          <p className="mt-1 text-sm text-slate-600">
            Permission-filtered search over active workplace policies with grounded citations.
          </p>
        </div>
        {user?.role === "ADMIN" && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={async () => {
                setError(null);
                setActionMsg(null);
                try {
                  const res = await api.reindexPolicies(false);
                  setActionMsg(
                    `Reindexed ${res.reindexed_count} policy version(s) for ${res.embedding_provider}/${res.embedding_model} (${res.skipped_count} already current, ${res.failed_count} failed).`
                  );
                  await loadPolicies();
                } catch (err) {
                  setError(err instanceof ApiError ? err.message : "Reindex failed.");
                }
              }}
              className="rounded border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Reindex Active Policies
            </button>
            <button
              type="button"
              onClick={() => setShowRegister((p) => !p)}
              className="rounded bg-teal-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-teal-800"
            >
              {showRegister ? "Cancel" : "Register Policy"}
            </button>
          </div>
        )}
      </div>

      {user?.role === "ADMIN" && providerStatus && (
        <div className="mt-3 rounded border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-600">
          Embeddings: {providerStatus.embedding_provider} ({providerStatus.embedding_model},{" "}
          {providerStatus.embedding_dimensions}d) · Answerer: {providerStatus.llm_provider} (
          {providerStatus.llm_model})
        </div>
      )}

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
        <h2 className="text-base font-semibold text-slate-900">Ask a Policy Question</h2>
        <form onSubmit={handleQuery} className="mt-3 flex flex-wrap gap-3">
          <input
            type="text"
            required
            minLength={3}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g., When should healthcare staff use soap and water instead of alcohol rub?"
            className="flex-1 rounded border border-slate-300 px-3 py-2 text-sm focus:border-teal-600 focus:outline-none"
          />
          <button
            type="submit"
            disabled={querying}
            className="rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60"
          >
            {querying ? "Searching..." : "Search Policies"}
          </button>
        </form>

        {answerResult && (
          <div className="mt-4 rounded-md border border-slate-200 bg-slate-50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span
                className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-semibold ${
                  answerResult.status === "ANSWERED"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-amber-200 bg-amber-50 text-amber-900"
                }`}
              >
                {answerResult.status.replace(/_/g, " ")}
              </span>
              <span className="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-xs text-slate-600">
                Mode: {answerResult.generation_mode}
              </span>
            </div>

            {answerResult.fallback_reason && (
              <p className="mt-2 rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-900">
                Fallback notice: {answerResult.fallback_reason}
              </p>
            )}

            <p className="mt-3 text-sm leading-relaxed text-slate-900">{answerResult.answer}</p>

            {answerResult.injection_filtered_count > 0 && (
              <p className="mt-2 text-xs font-medium text-amber-800">
                Note: {answerResult.injection_filtered_count} retrieved excerpt(s) contained
                instruction-like patterns that were neutralized.
              </p>
            )}

            {answerResult.citations.length > 0 && (
              <div className="mt-4 space-y-2 border-t border-slate-200 pt-3">
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                  Source Citations ({answerResult.citations.length})
                </div>
                {answerResult.citations.map((cit) => (
                  <div
                    key={cit.chunk_id}
                    className="rounded border border-slate-200 bg-white p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">
                        {cit.document_code} — {cit.document_title} (v{cit.version_number}, p.
                        {cit.page_number}
                        {cit.section_title ? ` · ${cit.section_title}` : ""})
                      </span>
                      <span className="font-mono text-slate-500">score {cit.score}</span>
                    </div>
                    <p className="mt-1.5 text-slate-700">{cit.excerpt}</p>
                    <div className="mt-1 text-[11px] text-slate-500">
                      Source: {cit.source_type.replace(/_/g, " ")}
                      {cit.source_attribution ? ` · ${cit.source_attribution}` : ""}
                      {cit.license_info ? ` (${cit.license_info})` : ""}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      {showRegister && user?.role === "ADMIN" && (
        <form
          onSubmit={handleRegisterPolicy}
          className="mt-5 rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
        >
          <h2 className="text-base font-semibold text-slate-900">Register Policy Document</h2>
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="pol-code" className="block text-xs font-medium text-slate-700">
                Policy Code
              </label>
              <input
                id="pol-code"
                required
                value={regForm.code}
                onChange={(e) => setRegForm({ ...regForm, code: e.target.value })}
                placeholder="POL-PPE-01"
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm font-mono uppercase"
              />
            </div>
            <div>
              <label htmlFor="pol-title" className="block text-xs font-medium text-slate-700">
                Title
              </label>
              <input
                id="pol-title"
                required
                value={regForm.title}
                onChange={(e) => setRegForm({ ...regForm, title: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="pol-cat" className="block text-xs font-medium text-slate-700">
                Category
              </label>
              <input
                id="pol-cat"
                required
                value={regForm.category}
                onChange={(e) => setRegForm({ ...regForm, category: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="pol-vis" className="block text-xs font-medium text-slate-700">
                Visibility Scope
              </label>
              <select
                id="pol-vis"
                value={regForm.visibility_scope}
                onChange={(e) =>
                  setRegForm({
                    ...regForm,
                    visibility_scope: e.target.value as PolicyVisibilityScope,
                  })
                }
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="ALL_STAFF">ALL_STAFF</option>
                <option value="DEPARTMENT">DEPARTMENT</option>
                <option value="MANAGERS_ONLY">MANAGERS_ONLY</option>
                <option value="ADMIN_ONLY">ADMIN_ONLY</option>
              </select>
            </div>
            <div>
              <label htmlFor="pol-dept" className="block text-xs font-medium text-slate-700">
                Department (required for DEPARTMENT)
              </label>
              <input
                id="pol-dept"
                value={regForm.department}
                onChange={(e) => setRegForm({ ...regForm, department: e.target.value })}
                placeholder="Emergency"
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="pol-src-type" className="block text-xs font-medium text-slate-700">
                Source Type
              </label>
              <select
                id="pol-src-type"
                value={regForm.source_type}
                onChange={(e) =>
                  setRegForm({ ...regForm, source_type: e.target.value as PolicySourceType })
                }
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="INTERNAL_IMPORTED">INTERNAL_IMPORTED</option>
                <option value="PUBLIC_ATTRIBUTION">PUBLIC_ATTRIBUTION</option>
                <option value="SYNTHETIC_SAMPLE">SYNTHETIC_SAMPLE</option>
              </select>
            </div>
            <div className="sm:col-span-3">
              <label htmlFor="pol-desc" className="block text-xs font-medium text-slate-700">
                Description
              </label>
              <input
                id="pol-desc"
                required
                value={regForm.description}
                onChange={(e) => setRegForm({ ...regForm, description: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="pol-attr" className="block text-xs font-medium text-slate-700">
                Source Attribution
              </label>
              <input
                id="pol-attr"
                value={regForm.source_attribution}
                onChange={(e) => setRegForm({ ...regForm, source_attribution: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="pol-lic" className="block text-xs font-medium text-slate-700">
                License Info
              </label>
              <input
                id="pol-lic"
                value={regForm.license_info}
                onChange={(e) => setRegForm({ ...regForm, license_info: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div className="mt-4 flex justify-end">
            <button
              type="submit"
              className="rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"
            >
              Save Policy
            </button>
          </div>
        </form>
      )}

      <section className="mt-5 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-base font-semibold text-slate-900">Authorized Policy Library</h2>
        </div>
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading policies...</div>
        ) : policies.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No authorized policies available.
          </div>
        ) : (
          <div className="divide-y divide-slate-200">
            {policies.map((doc) => (
              <div key={doc.id} className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs text-slate-500">{doc.code}</span>
                      <span className="font-semibold text-slate-900">{doc.title}</span>
                      <span className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-700">
                        {doc.visibility_scope}
                        {doc.department ? ` (${doc.department})` : ""}
                      </span>
                      <span className="rounded border border-sky-200 bg-sky-50 px-2 py-0.5 text-xs font-medium text-sky-800">
                        {doc.source_type.replace(/_/g, " ")}
                      </span>
                    </div>
                    <p className="mt-1 text-sm text-slate-600">{doc.description}</p>
                    {doc.source_attribution && (
                      <p className="mt-1 text-xs text-slate-500">
                        Attribution: {doc.source_attribution}
                        {doc.license_info ? ` · ${doc.license_info}` : ""}
                      </p>
                    )}
                  </div>

                  {user?.role === "ADMIN" && (
                    <label className="cursor-pointer rounded border border-teal-700 bg-white px-3 py-1.5 text-xs font-semibold text-teal-800 hover:bg-teal-50">
                      Upload New Version
                      <input
                        type="file"
                        className="hidden"
                        accept=".pdf,.txt"
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          if (file) handleUploadVersion(doc.id, file);
                        }}
                      />
                    </label>
                  )}
                </div>

                {doc.versions.length > 0 && (
                  <div className="mt-3 space-y-2">
                    {doc.versions.map((ver) => (
                      <div
                        key={ver.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono font-semibold text-slate-800">
                            v{ver.version_number}
                          </span>
                          <span
                            className={`rounded border px-1.5 py-0.5 font-semibold ${
                              ver.status === "ACTIVE"
                                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                                : "border-slate-300 bg-slate-200 text-slate-700"
                            }`}
                          >
                            {ver.status}
                          </span>
                          <span
                            className={`rounded border px-1.5 py-0.5 font-semibold ${
                              ver.processing_status === "READY"
                                ? "border-teal-200 bg-teal-50 text-teal-800"
                                : ver.processing_status === "FAILED"
                                  ? "border-rose-200 bg-rose-50 text-rose-800"
                                  : "border-amber-200 bg-amber-50 text-amber-800"
                            }`}
                          >
                            {ver.processing_status}
                          </span>
                          <span className="text-slate-600">
                            {ver.chunk_count} chunk(s) · {ver.source_document_original_name}
                          </span>
                          {ver.processing_error && (
                            <span className="text-rose-700">Error: {ver.processing_error}</span>
                          )}
                        </div>

                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              api.downloadPolicyDocument(
                                ver.id,
                                ver.source_document_original_name || `policy-v${ver.version_number}`
                              )
                            }
                            className="rounded border border-slate-300 bg-white px-2 py-1 font-medium text-slate-700 hover:bg-slate-100"
                          >
                            Download
                          </button>
                          {user?.role === "ADMIN" && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleReprocess(ver.id)}
                                className="rounded border border-slate-300 bg-white px-2 py-1 font-medium text-slate-700 hover:bg-slate-100"
                              >
                                Reprocess
                              </button>
                              {ver.status === "ACTIVE" && (
                                <button
                                  type="button"
                                  onClick={() => handleArchive(ver.id)}
                                  className="rounded border border-rose-300 bg-white px-2 py-1 font-medium text-rose-700 hover:bg-rose-50"
                                >
                                  Archive
                                </button>
                              )}
                            </>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </AppShell>
  );
}
