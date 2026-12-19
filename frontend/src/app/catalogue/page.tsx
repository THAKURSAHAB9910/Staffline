"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { ApiError, api } from "@/lib/api";
import type { CredentialType } from "@/lib/types";

export default function CataloguePage() {
  const { user } = useAuth();
  const [types, setTypes] = useState<CredentialType[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);

  const [form, setForm] = useState({
    code: "",
    name: "",
    category: "Clinical Certification",
    description: "",
    requires_verification: true,
    is_required_for_readiness: true,
    validity_period_days: "365",
    requires_expiry_date: true,
  });

  const loadCatalogue = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.listCatalogue(user.role === "ADMIN");
      setTypes(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load credential catalogue.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    loadCatalogue();
  }, [loadCatalogue]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.createCredentialType({
        code: form.code.trim().toUpperCase(),
        name: form.name.trim(),
        category: form.category.trim(),
        description: form.description.trim(),
        requires_verification: form.requires_verification,
        is_required_for_readiness: form.is_required_for_readiness,
        validity_period_days: form.validity_period_days ? Number(form.validity_period_days) : null,
        requires_expiry_date: form.requires_expiry_date,
      });
      setShowCreate(false);
      setForm({
        code: "",
        name: "",
        category: "Clinical Certification",
        description: "",
        requires_verification: true,
        is_required_for_readiness: true,
        validity_period_days: "365",
        requires_expiry_date: true,
      });
      await loadCatalogue();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to create credential type.");
    }
  }

  async function toggleActive(item: CredentialType) {
    setError(null);
    try {
      await api.updateCredentialType(item.id, { is_active: !item.is_active });
      await loadCatalogue();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to update credential type.");
    }
  }

  return (
    <AppShell>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Credential Catalogue</h1>
          <p className="mt-1 text-sm text-slate-600">
            Configured workforce credentials, verification rules, and validity requirements.
          </p>
        </div>
        {user?.role === "ADMIN" && (
          <button
            type="button"
            onClick={() => setShowCreate((p) => !p)}
            className="rounded bg-teal-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-teal-800"
          >
            {showCreate ? "Cancel" : "New Credential Type"}
          </button>
        )}
      </div>

      {error && (
        <div className="mt-4 rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {showCreate && user?.role === "ADMIN" && (
        <form
          onSubmit={handleCreate}
          className="mt-5 rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
        >
          <h2 className="text-base font-semibold text-slate-900">Add Credential Type</h2>
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Code</label>
              <input
                required
                value={form.code}
                onChange={(e) => setForm({ ...form, code: e.target.value })}
                placeholder="PALS_CERT"
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm font-mono uppercase"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Name</label>
              <input
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Category</label>
              <input
                required
                value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-slate-700">Description</label>
              <input
                required
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Validity Days (blank = no auto-expiry)
              </label>
              <input
                type="number"
                min={1}
                value={form.validity_period_days}
                onChange={(e) => setForm({ ...form, validity_period_days: e.target.value })}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div className="mt-4 flex flex-wrap gap-5 text-sm text-slate-700">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={form.requires_verification}
                onChange={(e) => setForm({ ...form, requires_verification: e.target.checked })}
              />
              Requires Manager Verification &amp; Evidence
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={form.is_required_for_readiness}
                onChange={(e) =>
                  setForm({ ...form, is_required_for_readiness: e.target.checked })
                }
              />
              Required for Readiness
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={form.requires_expiry_date}
                onChange={(e) => setForm({ ...form, requires_expiry_date: e.target.checked })}
              />
              Requires Expiry Date
            </label>
          </div>
          <div className="mt-4 flex justify-end">
            <button
              type="submit"
              className="rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"
            >
              Save Credential Type
            </button>
          </div>
        </form>
      )}

      <div className="mt-5 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading catalogue...</div>
        ) : types.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No credential types configured.
          </div>
        ) : (
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
              <tr>
                <th className="px-4 py-3">Code</th>
                <th className="px-4 py-3">Credential</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Verification</th>
                <th className="px-4 py-3">Validity</th>
                <th className="px-4 py-3">Readiness</th>
                {user?.role === "ADMIN" && <th className="px-4 py-3 text-right">Status</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {types.map((ct) => (
                <tr key={ct.id} className={!ct.is_active ? "bg-slate-50 opacity-60" : ""}>
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">{ct.code}</td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{ct.name}</div>
                    <div className="text-xs text-slate-500">{ct.description}</div>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{ct.category}</td>
                  <td className="px-4 py-3 text-xs">
                    {ct.requires_verification ? "Evidence + Review" : "Self-Attested"}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-700">
                    {ct.validity_period_days ? `${ct.validity_period_days} days` : "No fixed term"}
                  </td>
                  <td className="px-4 py-3 text-xs">
                    {ct.is_required_for_readiness ? (
                      <span className="font-semibold text-teal-800">Required</span>
                    ) : (
                      <span className="text-slate-500">Optional</span>
                    )}
                  </td>
                  {user?.role === "ADMIN" && (
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => toggleActive(ct)}
                        className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        {ct.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </AppShell>
  );
}
