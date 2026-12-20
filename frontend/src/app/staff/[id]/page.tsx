"use client";

import { useParams } from "next/navigation";
import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { ReadinessPanel } from "@/components/ReadinessPanel";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type {
  CredentialType,
  EmploymentStatus,
  StaffCredential,
  StaffReadiness,
  StaffRole,
  StaffSummary,
} from "@/lib/types";

export default function StaffProfilePage() {
  const params = useParams<{ id: string }>();
  const staffId = Number(params.id);
  const { user } = useAuth();

  const [profile, setProfile] = useState<StaffSummary | null>(null);
  const [readiness, setReadiness] = useState<StaffReadiness | null>(null);
  const [credentials, setCredentials] = useState<StaffCredential[]>([]);
  const [catalogue, setCatalogue] = useState<CredentialType[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  // Submission form state (for owner)
  const [credTypeId, setCredTypeId] = useState<string>("");
  const [issueDate, setIssueDate] = useState("");
  const [expiryDate, setExpiryDate] = useState("");
  const [notes, setNotes] = useState("");
  const [evidenceFile, setEvidenceFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Rejection reason state per credential
  const [rejectReasonById, setRejectReasonById] = useState<Record<number, string>>({});
  const [rejectingId, setRejectingId] = useState<number | null>(null);

  // Admin edit profile & role state
  const [showEditProfile, setShowEditProfile] = useState(false);
  const [editForm, setEditForm] = useState<{
    full_name: string;
    department: string;
    job_role: string;
    role: StaffRole;
    employment_status: EmploymentStatus;
  }>({
    full_name: "",
    department: "",
    job_role: "",
    role: "STAFF",
    employment_status: "ACTIVE",
  });
  const [savingProfile, setSavingProfile] = useState(false);

  const loadAll = useCallback(async () => {
    if (!Number.isFinite(staffId)) return;
    setLoading(true);
    setError(null);
    try {
      const [p, r, creds, cat] = await Promise.all([
        api.getStaff(staffId),
        api.getStaffReadiness(staffId),
        api.listCredentials({ staff_id: staffId }),
        api.listCatalogue(false),
      ]);
      setProfile(p);
      setEditForm({
        full_name: p.full_name,
        department: p.department,
        job_role: p.job_role,
        role: p.role,
        employment_status: p.employment_status,
      });
      setReadiness(r);
      setCredentials(creds);
      setCatalogue(cat);
      if (cat.length > 0 && !credTypeId) {
        setCredTypeId(String(cat[0].id));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load staff profile.");
    } finally {
      setLoading(false);
    }
  }, [staffId, credTypeId]);

  useEffect(() => {
    if (user) {
      loadAll();
    }
  }, [user, loadAll]);

  async function handleUpdateStaffProfile(e: React.FormEvent) {
    e.preventDefault();
    if (!profile) return;
    setError(null);
    setActionMsg(null);
    setSavingProfile(true);
    try {
      await api.updateStaff(profile.id, editForm);
      setShowEditProfile(false);
      setActionMsg("Staff details and role updated.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to update staff details.");
    } finally {
      setSavingProfile(false);
    }
  }

  const isOwner = user?.id === staffId;
  const canReview =
    !!user &&
    !!profile &&
    user.id !== profile.id &&
    (user.role === "ADMIN" ||
      (user.role === "MANAGER" && user.department === profile.department));

  async function handleSubmitCredential(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setActionMsg(null);
    setSubmitting(true);
    try {
      const created = await api.submitCredential({
        credential_type_id: Number(credTypeId),
        issue_date: issueDate,
        expiry_date: expiryDate || null,
        notes: notes || null,
      });
      if (evidenceFile) {
        await api.uploadCredentialDocument(created.id, evidenceFile);
      }
      setIssueDate("");
      setExpiryDate("");
      setNotes("");
      setEvidenceFile(null);
      setActionMsg("Credential submitted for review.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Submission failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleUploadFile(credId: number, file: File) {
    setError(null);
    setActionMsg(null);
    try {
      await api.uploadCredentialDocument(credId, file);
      setActionMsg("Source evidence uploaded.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed.");
    }
  }

  async function handleResubmit(cred: StaffCredential) {
    setError(null);
    setActionMsg(null);
    try {
      await api.resubmitCredential(cred.id, {
        issue_date: cred.issue_date,
        expiry_date: cred.expiry_date,
        notes: cred.notes,
      });
      setActionMsg("Credential resubmitted for manager review.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Resubmission failed.");
    }
  }

  async function handleTransition(
    credId: number,
    targetStatus: "UNDER_REVIEW" | "VERIFIED" | "REJECTED",
    reason?: string
  ) {
    setError(null);
    setActionMsg(null);
    try {
      await api.transitionCredential(credId, {
        target_status: targetStatus,
        rejection_reason: reason,
      });
      setRejectingId(null);
      setActionMsg(`Credential updated to ${targetStatus.replace(/_/g, " ")}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Status update failed.");
    }
  }

  return (
    <AppShell>
      {loading ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading staff profile and credential readiness...
        </div>
      ) : error && !profile ? (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
          {error}
        </div>
      ) : (
        profile && (
          <div className="space-y-6">
            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="font-mono text-xs text-slate-500">{profile.staff_code}</div>
                  <h1 className="mt-1 text-xl font-semibold text-slate-900">
                    {profile.full_name}
                  </h1>
                  <p className="text-sm text-slate-600">
                    {profile.job_role} · {profile.department} · {profile.work_email}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={profile.employment_status} />
                  <span className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-600">
                    {profile.role}
                  </span>
                  {user?.role === "ADMIN" && (
                    <button
                      type="button"
                      onClick={() => setShowEditProfile((prev) => !prev)}
                      className="rounded border border-teal-300 bg-teal-50 px-2.5 py-1 text-xs font-semibold text-teal-800 hover:bg-teal-100"
                    >
                      {showEditProfile ? "Cancel Edit" : "Edit Details & Role"}
                    </button>
                  )}
                </div>
              </div>

              {user?.role === "ADMIN" && showEditProfile && (
                <form
                  onSubmit={handleUpdateStaffProfile}
                  className="mt-4 grid grid-cols-1 gap-3 border-t border-slate-200 pt-4 sm:grid-cols-2 lg:grid-cols-5"
                >
                  <div>
                    <label
                      htmlFor="edit-full-name"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Full Name
                    </label>
                    <input
                      id="edit-full-name"
                      type="text"
                      required
                      value={editForm.full_name}
                      onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })}
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="edit-department"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Department
                    </label>
                    <input
                      id="edit-department"
                      type="text"
                      required
                      value={editForm.department}
                      onChange={(e) => setEditForm({ ...editForm, department: e.target.value })}
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="edit-job-role"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Job Role
                    </label>
                    <input
                      id="edit-job-role"
                      type="text"
                      required
                      value={editForm.job_role}
                      onChange={(e) => setEditForm({ ...editForm, job_role: e.target.value })}
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="edit-rbac-role" className="block text-xs font-medium text-slate-700">
                      RBAC Role
                    </label>
                    <select
                      id="edit-rbac-role"
                      value={editForm.role}
                      onChange={(e) =>
                        setEditForm({ ...editForm, role: e.target.value as StaffRole })
                      }
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    >
                      <option value="STAFF">STAFF</option>
                      <option value="MANAGER">MANAGER</option>
                      <option value="ADMIN">ADMIN</option>
                    </select>
                  </div>
                  <div>
                    <label
                      htmlFor="edit-emp-status"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Employment Status
                    </label>
                    <select
                      id="edit-emp-status"
                      value={editForm.employment_status}
                      onChange={(e) =>
                        setEditForm({
                          ...editForm,
                          employment_status: e.target.value as EmploymentStatus,
                        })
                      }
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    >
                      <option value="ACTIVE">ACTIVE</option>
                      <option value="ON_LEAVE">ON_LEAVE</option>
                      <option value="SUSPENDED">SUSPENDED</option>
                      <option value="TERMINATED">TERMINATED</option>
                    </select>
                  </div>
                  <div className="sm:col-span-2 lg:col-span-5 flex justify-end">
                    <button
                      type="submit"
                      disabled={savingProfile}
                      className="rounded bg-teal-700 px-4 py-1.5 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
                    >
                      {savingProfile ? "Saving..." : "Save Staff Changes"}
                    </button>
                  </div>
                </form>
              )}
            </section>

            {error && (
              <div
                role="alert"
                className="rounded border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
              >
                {error}
              </div>
            )}

            {actionMsg && (
              <div className="rounded border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
                {actionMsg}
              </div>
            )}

            {readiness && <ReadinessPanel readiness={readiness} />}

            {isOwner && (
              <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-base font-semibold text-slate-900">Submit Credential</h2>
                <p className="mt-1 text-sm text-slate-600">
                  Submissions enter <span className="font-semibold">PENDING</span> status and
                  require authorized manager verification.
                </p>
                <form
                  onSubmit={handleSubmitCredential}
                  className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
                >
                  <div>
                    <label
                      htmlFor="cred-type"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Credential Type
                    </label>
                    <select
                      id="cred-type"
                      value={credTypeId}
                      onChange={(e) => setCredTypeId(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                    >
                      {catalogue.map((ct) => (
                        <option key={ct.id} value={ct.id}>
                          {ct.name} ({ct.code})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="issue-date"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Issue Date
                    </label>
                    <input
                      id="issue-date"
                      type="date"
                      required
                      value={issueDate}
                      onChange={(e) => setIssueDate(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="expiry-date"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Expiry Date (Optional if auto-calculated)
                    </label>
                    <input
                      id="expiry-date"
                      type="date"
                      value={expiryDate}
                      onChange={(e) => setExpiryDate(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="evidence-file"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Source Document (PDF, PNG, JPG, TXT)
                    </label>
                    <input
                      id="evidence-file"
                      type="file"
                      accept=".pdf,.png,.jpg,.jpeg,.txt"
                      onChange={(e) => setEvidenceFile(e.target.files?.[0] || null)}
                      className="mt-1 w-full text-xs text-slate-600"
                    />
                  </div>

                  <div className="sm:col-span-2 lg:col-span-3">
                    <label htmlFor="notes" className="block text-xs font-medium text-slate-700">
                      Notes
                    </label>
                    <input
                      id="notes"
                      type="text"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="Optional license number or reference note"
                      className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                    />
                  </div>

                  <div className="flex items-end">
                    <button
                      type="submit"
                      disabled={submitting || catalogue.length === 0}
                      className="w-full rounded bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60"
                    >
                      {submitting ? "Submitting..." : "Submit Credential"}
                    </button>
                  </div>
                </form>
              </section>
            )}

            <section className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
              <div className="border-b border-slate-200 px-5 py-4">
                <h2 className="text-base font-semibold text-slate-900">Submitted Credentials</h2>
              </div>
              {credentials.length === 0 ? (
                <div className="p-8 text-center text-sm text-slate-500">
                  No credentials have been submitted for this staff member yet.
                </div>
              ) : (
                <div className="divide-y divide-slate-200">
                  {credentials.map((cred) => (
                    <div key={cred.id} className="p-5">
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div>
                          <div className="flex items-center gap-2.5">
                            <span className="font-semibold text-slate-900">
                              {cred.credential_type_name}
                            </span>
                            <StatusBadge status={cred.effective_status} />
                          </div>
                          <div className="mt-1 text-xs text-slate-600">
                            Category: {cred.credential_category} · Issued:{" "}
                            <span className="font-mono">{cred.issue_date}</span> · Expires:{" "}
                            <span className="font-mono">{cred.expiry_date || "None"}</span>
                          </div>
                          {cred.verified_by_name && (
                            <div className="mt-1 text-xs text-slate-500">
                              Reviewed by {cred.verified_by_name} on{" "}
                              {cred.verified_at
                                ? new Date(cred.verified_at).toLocaleString()
                                : "—"}
                            </div>
                          )}
                          {cred.rejection_reason && (
                            <div className="mt-2 rounded border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs text-rose-800">
                              Rejection reason: {cred.rejection_reason}
                            </div>
                          )}
                          {cred.notes && (
                            <div className="mt-1 text-xs text-slate-600">Notes: {cred.notes}</div>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          {cred.has_source_document ? (
                            <button
                              type="button"
                              onClick={() =>
                                api.downloadCredentialDocument(
                                  cred.id,
                                  cred.source_document_original_name || "evidence"
                                )
                              }
                              className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                            >
                              Download Evidence ({cred.source_document_original_name})
                            </button>
                          ) : (
                            <span className="text-xs font-medium text-amber-700">
                              No source document
                            </span>
                          )}

                          {isOwner &&
                            (cred.effective_status === "PENDING" ||
                              cred.effective_status === "REJECTED" ||
                              cred.effective_status === "EXPIRED") && (
                              <label className="cursor-pointer rounded border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100">
                                Upload Evidence
                                <input
                                  type="file"
                                  className="hidden"
                                  accept=".pdf,.png,.jpg,.jpeg,.txt"
                                  onChange={(e) => {
                                    const file = e.target.files?.[0];
                                    if (file) handleUploadFile(cred.id, file);
                                  }}
                                />
                              </label>
                            )}

                          {isOwner &&
                            (cred.effective_status === "REJECTED" ||
                              cred.effective_status === "EXPIRED") && (
                              <button
                                type="button"
                                onClick={() => handleResubmit(cred)}
                                className="rounded bg-teal-700 px-3 py-1 text-xs font-semibold text-white hover:bg-teal-800"
                              >
                                Resubmit
                              </button>
                            )}

                          {canReview && cred.effective_status === "PENDING" && (
                            <button
                              type="button"
                              onClick={() => handleTransition(cred.id, "UNDER_REVIEW")}
                              className="rounded bg-sky-700 px-3 py-1 text-xs font-semibold text-white hover:bg-sky-800"
                            >
                              Begin Review
                            </button>
                          )}

                          {canReview && cred.effective_status === "UNDER_REVIEW" && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleTransition(cred.id, "VERIFIED")}
                                className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                              >
                                Verify
                              </button>
                              <button
                                type="button"
                                onClick={() => setRejectingId(cred.id)}
                                className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-800"
                              >
                                Reject
                              </button>
                            </>
                          )}
                        </div>
                      </div>

                      {canReview && rejectingId === cred.id && (
                        <div className="mt-3 flex flex-wrap items-center gap-2 rounded border border-rose-200 bg-rose-50 p-3">
                          <input
                            type="text"
                            placeholder="Enter required rejection reason..."
                            value={rejectReasonById[cred.id] || ""}
                            onChange={(e) =>
                              setRejectReasonById({
                                ...rejectReasonById,
                                [cred.id]: e.target.value,
                              })
                            }
                            className="flex-1 rounded border border-rose-300 bg-white px-3 py-1.5 text-sm"
                          />
                          <button
                            type="button"
                            onClick={() =>
                              handleTransition(cred.id, "REJECTED", rejectReasonById[cred.id] || "")
                            }
                            className="rounded bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-800"
                          >
                            Confirm Reject
                          </button>
                          <button
                            type="button"
                            onClick={() => setRejectingId(null)}
                            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
                          >
                            Cancel
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        )
      )}
    </AppShell>
  );
}
