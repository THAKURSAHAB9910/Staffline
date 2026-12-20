"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  Calendar,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  Info,
  Mic,
  MicOff,
  RotateCcw,
  ShieldCheck,
  Sliders,
  Sparkles,
  Square,
  Volume2,
  Wrench,
  XCircle,
} from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { useAuth } from "../../components/AuthProvider";
import { ApiError, api } from "../../lib/api";
import type {
  AssistantConfirmResponse,
  AssistantQueryResponse,
  AssistantSuggestedQuestion,
  AssistantWorkflowType,
  AssistantWorkspace,
} from "../../lib/types";

type VoiceInputState = "idle" | "listening" | "unsupported" | "denied";
type SpeechPlaybackState = "idle" | "speaking" | "unsupported" | "error";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

function getCategoryIcon(category: string) {
  const key = category.toLowerCase();
  if (key.includes("risk")) return <AlertTriangle className="h-4 w-4 text-amber-600" />;
  if (key.includes("schedul")) return <Calendar className="h-4 w-4 text-teal-600" />;
  if (key.includes("policy") || key.includes("policies"))
    return <FileText className="h-4 w-4 text-sky-600" />;
  if (key.includes("approv") || key.includes("cred"))
    return <ClipboardCheck className="h-4 w-4 text-emerald-600" />;
  if (key.includes("sim")) return <Sliders className="h-4 w-4 text-indigo-600" />;
  if (key.includes("govern") || key.includes("audit"))
    return <ShieldCheck className="h-4 w-4 text-slate-700" />;
  return <Sparkles className="h-4 w-4 text-teal-600" />;
}

function metricToneClasses(tone: "neutral" | "good" | "warn" | "critical") {
  if (tone === "good") return "border-emerald-200 bg-emerald-50/70 text-emerald-900";
  if (tone === "warn") return "border-amber-200 bg-amber-50/70 text-amber-900";
  if (tone === "critical") return "border-rose-200 bg-rose-50/70 text-rose-900";
  return "border-slate-200 bg-slate-50/80 text-slate-900";
}

function severityBadgeClasses(severity: "HIGH" | "MEDIUM" | "LOW") {
  if (severity === "HIGH") return "bg-rose-100 text-rose-800 border-rose-200";
  if (severity === "MEDIUM") return "bg-amber-100 text-amber-800 border-amber-200";
  return "bg-sky-100 text-sky-800 border-sky-200";
}

function scopeBadgeClasses(scope: "Personal" | "Department" | "Organization") {
  if (scope === "Organization") return "bg-indigo-50 text-indigo-700 border-indigo-200";
  if (scope === "Department") return "bg-teal-50 text-teal-700 border-teal-200";
  return "bg-slate-100 text-slate-700 border-slate-200";
}

export default function AssistantPage() {
  const { user } = useAuth();
  const [workspace, setWorkspace] = useState<AssistantWorkspace | null>(null);
  const [loadingWorkspace, setLoadingWorkspace] = useState(true);
  const [workflow, setWorkflow] = useState<AssistantWorkflowType>("workforce_operations");
  const [query, setQuery] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<AssistantQueryResponse | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [confirmResult, setConfirmResult] = useState<AssistantConfirmResponse | null>(null);

  const [voiceSupported, setVoiceSupported] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceInputState>("idle");
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [interimTranscript, setInterimTranscript] = useState("");
  const [ttsSupported, setTtsSupported] = useState(false);
  const [speechState, setSpeechState] = useState<SpeechPlaybackState>("idle");
  const [speechError, setSpeechError] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const voiceBaseQueryRef = useRef<string>("");
  const cancelledVoiceRef = useRef<boolean>(false);

  useEffect(() => {
    const recCtor = getSpeechRecognitionCtor();
    setVoiceSupported(Boolean(recCtor));
    if (!recCtor) {
      setVoiceState("unsupported");
    }
    const hasTts = typeof window !== "undefined" && "speechSynthesis" in window;
    setTtsSupported(hasTts);
    if (!hasTts) {
      setSpeechState("unsupported");
    }
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // ignore cleanup errors
        }
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  useEffect(() => {
    let active = true;
    setLoadingWorkspace(true);
    api
      .getAssistantWorkspace()
      .then((data) => {
        if (!active) return;
        setWorkspace(data);
        if (data.workflows.length > 0) {
          setWorkflow(data.workflows[0].value);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiError ? err.message : "Failed to load Copilot workspace.");
        }
      })
      .finally(() => {
        if (active) {
          setLoadingWorkspace(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  function startVoiceInput() {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceSupported(false);
      setVoiceState("unsupported");
      setVoiceNotice(
        "Voice input is not supported in this browser. Type your question in the text box below."
      );
      return;
    }
    if (voiceState === "listening") return;
    setVoiceNotice(null);
    setInterimTranscript("");
    cancelledVoiceRef.current = false;
    voiceBaseQueryRef.current = query.trim();

    try {
      const rec = new Ctor();
      rec.continuous = false;
      rec.interimResults = true;
      rec.lang = "en-US";
      rec.onresult = (event) => {
        if (cancelledVoiceRef.current) return;
        let finalText = "";
        let interimText = "";
        for (let i = 0; i < event.results.length; i += 1) {
          const res = event.results[i];
          const text = res[0]?.transcript ?? "";
          if (res.isFinal) {
            finalText += `${text} `;
          } else {
            interimText += text;
          }
        }
        setInterimTranscript(interimText.trim());
        const combinedFinal = [voiceBaseQueryRef.current, finalText.trim()]
          .filter(Boolean)
          .join(" ")
          .trim();
        if (finalText.trim()) {
          setQuery(combinedFinal);
        } else if (interimText.trim()) {
          setQuery([voiceBaseQueryRef.current, interimText.trim()].filter(Boolean).join(" "));
        }
      };
      rec.onerror = (event) => {
        if (cancelledVoiceRef.current) return;
        if (event.error === "not-allowed" || event.error === "service-not-allowed") {
          setVoiceState("denied");
          setVoiceNotice(
            "Microphone permission was denied. Allow microphone access or continue using text input."
          );
        } else if (event.error === "network") {
          setVoiceState("idle");
          setVoiceNotice(
            "Browser speech recognition requires a network connection to your browser's speech service. Type or edit your question directly."
          );
        } else {
          setVoiceState("idle");
          setVoiceNotice(
            `Voice input ended (${event.error || "no speech detected"}). You can edit the text box or try again.`
          );
        }
        setInterimTranscript("");
      };
      rec.onend = () => {
        recognitionRef.current = null;
        setInterimTranscript("");
        setVoiceState((prev) => (prev === "denied" ? "denied" : "idle"));
      };
      recognitionRef.current = rec;
      setVoiceState("listening");
      rec.start();
    } catch {
      setVoiceState("idle");
      setVoiceNotice("Could not start voice capture. Use text input instead.");
    }
  }

  function stopVoiceInput() {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore stop failure
      }
    }
    setVoiceState("idle");
    setInterimTranscript("");
  }

  function cancelVoiceInput() {
    cancelledVoiceRef.current = true;
    if (recognitionRef.current) {
      try {
        recognitionRef.current.abort();
      } catch {
        // ignore abort failure
      }
    }
    setQuery(voiceBaseQueryRef.current);
    setInterimTranscript("");
    setVoiceState("idle");
    setVoiceNotice("Voice capture cancelled.");
  }

  function stopSpeechPlayback() {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeechState((prev) => (prev === "unsupported" ? "unsupported" : "idle"));
  }

  function speakText(text: string) {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      setTtsSupported(false);
      setSpeechState("unsupported");
      return;
    }
    setSpeechError(null);
    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = "en-US";
      utterance.onstart = () => setSpeechState("speaking");
      utterance.onend = () => setSpeechState("idle");
      utterance.onerror = () => {
        setSpeechState("error");
        setSpeechError("Speech playback failed in this browser.");
      };
      setSpeechState("speaking");
      window.speechSynthesis.speak(utterance);
    } catch {
      setSpeechState("error");
      setSpeechError("Speech playback is unavailable.");
    }
  }

  async function executeQuery(targetWorkflow: AssistantWorkflowType, targetQuery: string) {
    if (!targetQuery.trim() || submitting) return;
    setError(null);
    setConfirmResult(null);
    setSubmitting(true);
    stopSpeechPlayback();
    try {
      const res = await api.queryAssistant({
        workflow: targetWorkflow,
        query: targetQuery.trim(),
      });
      setResponse(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Assistant query failed.");
      setResponse(null);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleQuery(e: React.FormEvent) {
    e.preventDefault();
    await executeQuery(workflow, query);
  }

  function handleSuggestedQuestion(sq: AssistantSuggestedQuestion) {
    setWorkflow(sq.workflow);
    setQuery(sq.question);
    void executeQuery(sq.workflow, sq.question);
  }

  async function handleProposalDecision(confirmed: boolean) {
    if (!response?.proposed_action || confirming) return;
    setConfirming(true);
    setError(null);
    try {
      const res = await api.confirmAssistantProposal(
        response.proposed_action.proposal_uid,
        confirmed
      );
      setConfirmResult(res);
      setResponse((prev) =>
        prev && prev.proposed_action
          ? {
              ...prev,
              proposed_action: {
                ...prev.proposed_action,
                status: res.status,
              },
            }
          : prev
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Action confirmation failed.");
    } finally {
      setConfirming(false);
    }
  }

  const roleBadgeLabel =
    workspace?.role_label ??
    (user?.role === "ADMIN" ? "Administrator" : user?.role === "MANAGER" ? "Department Manager" : "Employee");

  return (
    <AppShell>
      <div className="space-y-6">
        {/* Top Copilot Header */}
        <header className="relative overflow-hidden rounded-2xl border border-slate-200/90 bg-white p-6 shadow-sm">
          <div className="pointer-events-none absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-teal-500 via-emerald-500 to-sky-500" />
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-xs font-semibold text-teal-800">
                  <Bot className="h-3.5 w-3.5" />
                  Staffline Workforce Copilot
                </span>
                <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-800">
                  {roleBadgeLabel}
                </span>
                {(workspace?.department || user?.department) && (
                  <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-800">
                    {workspace?.department || user?.department}
                  </span>
                )}
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                {workspace?.headline ?? "Workforce Copilot"}
              </h1>
              <p className="max-w-3xl text-sm text-slate-600">
                {workspace?.description ??
                  "Role-aware workforce intelligence grounded in verified Staffline records and authorized policies."}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <div className="inline-flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/70 px-3 py-2 text-xs font-medium text-emerald-900">
                <span className="h-2 w-2 rounded-full bg-emerald-500" />
                <span>
                  Assistant Ready ·{" "}
                  {workspace?.generation_mode === "llm" ? "Live LLM" : "Grounded Baseline"}
                </span>
              </div>
            </div>
          </div>
        </header>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
          >
            <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <span>{error}</span>
          </div>
        )}

        {/* Main Two-Column Copilot Workspace */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Left / Main Assistant Workspace */}
          <div className="space-y-6 lg:col-span-8">
            {/* Prompt Composer Card */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
              <form onSubmit={handleQuery} className="space-y-4">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="assistant-workflow"
                      className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-500"
                    >
                      Workflow
                    </label>
                    <select
                      id="assistant-workflow"
                      value={workflow}
                      onChange={(e) => setWorkflow(e.target.value as AssistantWorkflowType)}
                      className="w-full rounded-xl border border-slate-300 bg-slate-50/50 px-3 py-2.5 text-sm font-medium text-slate-900 transition focus:border-teal-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-teal-500/20"
                    >
                      {(workspace?.workflows ?? [
                        {
                          value: "workforce_operations" as AssistantWorkflowType,
                          label: "Workforce Operations Assistant",
                          description: "Query across authorized workforce data.",
                        },
                      ]).map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="flex flex-col justify-end">
                    <div className="rounded-xl border border-slate-200/80 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-600">
                      {workspace?.workflows.find((w) => w.value === workflow)?.description ??
                        "Server-verified permissions apply to every tool call."}
                    </div>
                  </div>
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <label
                      htmlFor="assistant-query"
                      className="block text-xs font-semibold uppercase tracking-wider text-slate-500"
                    >
                      Question or Request
                    </label>
                    {voiceState === "listening" && (
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-medium text-rose-700">
                        <span className="h-2 w-2 animate-pulse rounded-full bg-rose-500" />
                        Listening...
                      </span>
                    )}
                  </div>
                  <textarea
                    id="assistant-query"
                    rows={3}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder={
                      user?.role === "STAFF"
                        ? "Ask about your shifts, leave balance, timesheets, credentials, or workplace policies..."
                        : "Ask about coverage risks, pending approvals, What-If simulations, audit history, or policies..."
                    }
                    className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 placeholder:text-slate-400 transition focus:border-teal-500 focus:outline-none focus:ring-2 focus:ring-teal-500/20"
                  />
                  {interimTranscript && (
                    <p className="mt-1.5 text-xs text-teal-700">
                      Live transcript: {interimTranscript}
                    </p>
                  )}
                </div>

                {/* Voice + Submit Bar */}
                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {voiceState === "listening" ? (
                      <>
                        <button
                          type="button"
                          onClick={stopVoiceInput}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-rose-700"
                        >
                          <Square className="h-3.5 w-3.5" />
                          Stop Voice Input
                        </button>
                        <button
                          type="button"
                          onClick={cancelVoiceInput}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
                        >
                          <MicOff className="h-3.5 w-3.5" />
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        onClick={startVoiceInput}
                        disabled={!voiceSupported}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:border-teal-400 hover:bg-teal-50/40 hover:text-teal-900 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <Mic className="h-3.5 w-3.5 text-teal-600" />
                        Start Voice Input
                      </button>
                    )}

                    {query && (
                      <button
                        type="button"
                        onClick={() => {
                          setQuery("");
                          setResponse(null);
                          setConfirmResult(null);
                          setError(null);
                        }}
                        className="inline-flex items-center gap-1 rounded-xl px-2.5 py-2 text-xs font-medium text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        Clear
                      </button>
                    )}
                  </div>

                  <button
                    type="submit"
                    disabled={submitting || !query.trim() || loadingWorkspace}
                    className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-teal-800 focus:outline-none focus:ring-2 focus:ring-teal-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <Sparkles className="h-4 w-4 text-emerald-300" />
                    {submitting ? "Running Copilot..." : "Run Assistant"}
                  </button>
                </div>

                {voiceNotice && (
                  <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
                    {voiceNotice}
                  </p>
                )}
              </form>
            </section>

            {/* Role-Specific Suggested Question Cards */}
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Suggested Questions for {roleBadgeLabel}
                </h2>
                <span className="text-xs text-slate-400">Click to run</span>
              </div>

              {loadingWorkspace ? (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {[1, 2, 3, 4].map((idx) => (
                    <div
                      key={idx}
                      className="h-20 animate-pulse rounded-xl border border-slate-200 bg-slate-100/80"
                    />
                  ))}
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {(workspace?.suggested_questions ?? []).map((sq) => (
                    <button
                      key={sq.id}
                      type="button"
                      onClick={() => handleSuggestedQuestion(sq)}
                      disabled={submitting}
                      className="group flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3.5 text-left shadow-sm transition hover:border-teal-300 hover:bg-teal-50/30 disabled:opacity-60"
                    >
                      <div className="mt-0.5 rounded-lg border border-slate-200 bg-slate-50 p-2 transition group-hover:border-teal-200 group-hover:bg-white">
                        {getCategoryIcon(sq.category)}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-slate-900">{sq.title}</span>
                          <span className="text-[11px] font-medium text-slate-400">
                            {sq.category}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-2 text-xs text-slate-600">{sq.question}</p>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </section>

            {/* Submitting Skeleton */}
            {submitting && (
              <section
                aria-label="Loading assistant response"
                className="space-y-3 rounded-2xl border border-teal-200/70 bg-white p-6 shadow-sm"
              >
                <div className="h-4 w-48 animate-pulse rounded bg-slate-200" />
                <div className="h-3 w-full animate-pulse rounded bg-slate-100" />
                <div className="h-3 w-5/6 animate-pulse rounded bg-slate-100" />
              </section>
            )}

            {/* Empty State before first query */}
            {!submitting && !response && (
              <section className="rounded-2xl border border-dashed border-slate-300 bg-slate-50/70 p-6 text-center">
                <Bot className="mx-auto h-7 w-7 text-teal-600" />
                <h3 className="mt-2 text-sm font-semibold text-slate-900">
                  Ready to assist your {roleBadgeLabel.toLowerCase()} workflow
                </h3>
                <p className="mx-auto mt-1 max-w-md text-xs text-slate-600">
                  Select a suggested question above or enter a request. Answers are grounded in
                  verified Staffline records and your server-verified permissions.
                </p>
              </section>
            )}

            {/* Structured Assistant Response */}
            {!submitting && response && (
              <section className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                    <h2 className="text-base font-bold text-slate-900">
                      Assistant Summary (Synthesis)
                    </h2>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                        response.status === "ANSWERED"
                          ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                          : "border-amber-200 bg-amber-50 text-amber-800"
                      }`}
                    >
                      {response.status}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">
                      Mode: {response.generation_mode}
                    </span>
                    {ttsSupported &&
                      (speechState === "speaking" ? (
                        <button
                          type="button"
                          onClick={stopSpeechPlayback}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-amber-100 px-3 py-1.5 text-xs font-semibold text-amber-900 transition hover:bg-amber-200"
                        >
                          <Square className="h-3 w-3" />
                          Stop Speaking
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => speakText(response.answer)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
                        >
                          <Volume2 className="h-3.5 w-3.5 text-teal-600" />
                          Read Response
                        </button>
                      ))}
                  </div>
                </div>

                {speechError && (
                  <p className="text-xs text-amber-700">{speechError}</p>
                )}

                {response.fallback_reason && (
                  <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
                    <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                    <span>{response.fallback_reason}</span>
                  </div>
                )}

                <div className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-4 text-sm leading-relaxed text-slate-800">
                  {response.answer}
                </div>

                {/* Proposed Action Confirmation UI */}
                {response.proposed_action && (
                  <div className="rounded-xl border border-teal-200 bg-teal-50/60 p-4">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                      <div>
                        <p className="text-xs font-semibold uppercase tracking-wider text-teal-800">
                          Proposed Action (Requires Confirmation)
                        </p>
                        <p className="mt-1 text-sm font-medium text-slate-900">
                          {response.proposed_action.summary}
                        </p>
                        <p className="mt-0.5 text-xs text-slate-600">
                          Status: {response.proposed_action.status}
                        </p>
                      </div>
                      {response.proposed_action.status === "PROPOSED" && (
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            disabled={confirming}
                            onClick={() => handleProposalDecision(true)}
                            className="rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-50"
                          >
                            Confirm Action
                          </button>
                          <button
                            type="button"
                            disabled={confirming}
                            onClick={() => handleProposalDecision(false)}
                            className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
                          >
                            Decline
                          </button>
                        </div>
                      )}
                    </div>
                    {confirmResult && (
                      <p className="mt-2 text-xs font-medium text-emerald-800">
                        Action {confirmResult.status.toLowerCase()} cleanly.
                      </p>
                    )}
                  </div>
                )}

                {/* Verified Records (Tool Execution Evidence) */}
                <div className="space-y-2.5">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Verified Records (Tool Execution Evidence)
                  </h3>
                  {response.tools_executed.length === 0 ? (
                    <p className="text-xs text-slate-500">No tool executions recorded.</p>
                  ) : (
                    <div className="space-y-2">
                      {response.tools_executed.map((exec, idx) => (
                        <div
                          key={`${exec.tool_name}-${idx}`}
                          className="rounded-xl border border-slate-200 bg-white p-3"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-mono text-xs font-semibold text-slate-900">
                              {exec.tool_name}
                            </span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                                exec.status === "OK"
                                  ? "bg-emerald-50 text-emerald-700"
                                  : exec.status === "DENIED"
                                    ? "bg-rose-50 text-rose-700"
                                    : "bg-amber-50 text-amber-700"
                              }`}
                            >
                              {exec.status}
                            </span>
                          </div>
                          <p className="mt-1 text-xs text-slate-600">{exec.summary}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Policy Citations */}
                {response.citations.length > 0 && (
                  <div className="space-y-2.5">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Supporting Policy Citations
                    </h3>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      {response.citations.map((cit) => (
                        <div
                          key={`${cit.document_id}-${cit.chunk_id}`}
                          className="rounded-xl border border-sky-200/80 bg-sky-50/40 p-3 text-xs"
                        >
                          <div className="font-semibold text-slate-900">
                            {cit.document_title} ({cit.document_code} v{cit.version_number})
                          </div>
                          <div className="mt-0.5 text-[11px] text-slate-500">
                            {cit.section_title || "Policy excerpt"}
                            {cit.page_number ? ` · Page ${cit.page_number}` : ""}
                          </div>
                          <p className="mt-1.5 line-clamp-3 text-slate-700">{cit.excerpt}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </section>
            )}
          </div>

          {/* Right Intelligence Sidebar */}
          <aside className="space-y-6 lg:col-span-4">
            {/* Daily Workforce Brief */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Activity className="h-4 w-4 text-teal-600" />
                  <h2 className="text-sm font-bold text-slate-900">Daily Workforce Brief</h2>
                </div>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                  {roleBadgeLabel}
                </span>
              </div>

              {loadingWorkspace ? (
                <div className="mt-4 space-y-2.5">
                  <div className="h-12 animate-pulse rounded-xl bg-slate-100" />
                  <div className="grid grid-cols-2 gap-2">
                    <div className="h-14 animate-pulse rounded-xl bg-slate-100" />
                    <div className="h-14 animate-pulse rounded-xl bg-slate-100" />
                  </div>
                </div>
              ) : workspace ? (
                <div className="mt-3 space-y-4">
                  <p className="text-xs leading-relaxed text-slate-600">
                    {workspace.daily_brief.summary}
                  </p>

                  <div className="grid grid-cols-2 gap-2.5">
                    {workspace.daily_brief.metrics.map((m) => (
                      <div
                        key={m.label}
                        className={`rounded-xl border px-3 py-2.5 ${metricToneClasses(m.tone)}`}
                      >
                        <div className="text-[11px] font-medium opacity-80">{m.label}</div>
                        <div className="mt-0.5 text-base font-bold tracking-tight">{m.value}</div>
                      </div>
                    ))}
                  </div>

                  {workspace.daily_brief.alerts.length > 0 && (
                    <div className="space-y-2 pt-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                        Priority Alerts
                      </div>
                      {workspace.daily_brief.alerts.map((al, idx) => (
                        <Link
                          key={`${al.title}-${idx}`}
                          href={al.href}
                          className="block rounded-xl border border-slate-200 bg-slate-50/60 p-3 transition hover:border-teal-300 hover:bg-white"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-semibold text-slate-900">{al.title}</span>
                            <span
                              className={`rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${severityBadgeClasses(al.severity)}`}
                            >
                              {al.severity}
                            </span>
                          </div>
                          <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">{al.detail}</p>
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              ) : null}
            </section>

            {/* What-If Simulator Entry Point (Authorized Roles Only) */}
            {workspace?.can_simulate && (
              <section className="rounded-2xl border border-indigo-200/80 bg-gradient-to-br from-white to-indigo-50/50 p-5 shadow-sm">
                <div className="flex items-center gap-2">
                  <Sliders className="h-4 w-4 text-indigo-600" />
                  <h2 className="text-sm font-bold text-slate-900">What-If Workforce Simulator</h2>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                  Test hypothetical staff unavailability, leave overlaps, or capacity changes
                  without altering live schedules.
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() =>
                      handleSuggestedQuestion({
                        id: "quick-whatif",
                        title: "What-If Simulation",
                        question: "What if 1 nurse is unavailable this week?",
                        workflow: "manager_decision_support",
                        category: "Simulation",
                      })
                    }
                    className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:opacity-50"
                  >
                    Run Quick Simulation
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                  <Link
                    href="/dashboard"
                    className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
                  >
                    Risk Radar
                  </Link>
                </div>
              </section>
            )}

            {/* Authorized Tool Registry (Hides Unauthorized Tools) */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Wrench className="h-4 w-4 text-slate-700" />
                  <h2 className="text-sm font-bold text-slate-900">Authorized Tools</h2>
                </div>
                <span className="rounded-full bg-teal-50 px-2 py-0.5 text-[11px] font-semibold text-teal-800">
                  {workspace?.authorized_tools.length ?? 0} Active
                </span>
              </div>
              <p className="mt-1 text-[11px] text-slate-500">
                Tools shown reflect your server-verified permissions.
              </p>

              {loadingWorkspace ? (
                <div className="mt-3 space-y-2">
                  {[1, 2, 3].map((i) => (
                    <div key={i} className="h-14 animate-pulse rounded-xl bg-slate-100" />
                  ))}
                </div>
              ) : (
                <div className="mt-3 space-y-2">
                  {(workspace?.authorized_tools ?? []).map((tool) => (
                    <div
                      key={tool.name}
                      className="rounded-xl border border-slate-200/90 bg-slate-50/50 p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-900">{tool.title}</span>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${scopeBadgeClasses(tool.permission_scope)}`}
                        >
                          {tool.permission_scope}
                        </span>
                      </div>
                      <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                        {tool.name}
                      </div>
                      <p className="mt-1 text-[11px] leading-snug text-slate-600">
                        {tool.description}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </aside>
        </div>
      </div>
    </AppShell>
  );
}
