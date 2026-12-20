"use client";

import React, { useEffect, useRef, useState } from "react";
import { AppShell } from "../../components/AppShell";
import { useAuth } from "../../components/AuthProvider";
import { ApiError, api } from "../../lib/api";
import type {
  AssistantConfirmResponse,
  AssistantQueryResponse,
  AssistantToolInfo,
  AssistantWorkflowType,
  DailyWorkforceBrief,
} from "../../lib/types";

const WORKFLOW_OPTIONS: Array<{
  value: AssistantWorkflowType;
  label: string;
  description: string;
  managerOnly?: boolean;
}> = [
  {
    value: "workforce_operations",
    label: "Workforce Operations Assistant",
    description: "Query across authorized workforce schedules, leave, timesheets, and policies.",
  },
  {
    value: "policy_assistant",
    label: "Policy Assistant",
    description: "Ask policy questions grounded in authorized workplace documents with citations.",
  },
  {
    value: "staff_self_service",
    label: "Staff Self-Service Assistant",
    description: "Inspect your own upcoming shifts, leave balances, timesheets, and shift changes.",
  },
  {
    value: "manager_decision_support",
    label: "Manager Decision Support",
    description: "Summarize pending department approvals, leave overlaps, and credential readiness.",
    managerOnly: true,
  },
];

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

export default function AssistantPage() {
  const { user } = useAuth();
  const [tools, setTools] = useState<AssistantToolInfo[]>([]);
  const [loadingTools, setLoadingTools] = useState(true);
  const [workflow, setWorkflow] = useState<AssistantWorkflowType>("workforce_operations");
  const [query, setQuery] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<AssistantQueryResponse | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [confirmResult, setConfirmResult] = useState<AssistantConfirmResponse | null>(null);
  const [dailyBrief, setDailyBrief] = useState<DailyWorkforceBrief | null>(null);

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
    setLoadingTools(true);
    api
      .listAssistantTools()
      .then((data) => {
        if (active) {
          setTools(data);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiError ? err.message : "Failed to load assistant tools.");
        }
      })
      .finally(() => {
        if (active) {
          setLoadingTools(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!user || user.role === "STAFF") return;
    api
      .getDailyWorkforceBrief()
      .then(setDailyBrief)
      .catch(() => {
        // Non-blocking brief load
      });
  }, [user]);

  const visibleWorkflows = WORKFLOW_OPTIONS.filter(
    (opt) => !opt.managerOnly || (user && user.role !== "STAFF")
  );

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
            "Browser speech recognition service is unavailable in this browser or embedded webview (network error). Open in standard Chrome/Edge with microphone access, or type your question below."
          );
        } else if (event.error !== "aborted") {
          setVoiceState("idle");
          setVoiceNotice(`Voice capture stopped (${event.error}). You can edit the text or retry.`);
        }
      };
      rec.onend = () => {
        setInterimTranscript("");
        setVoiceState((prev) => (prev === "denied" || prev === "unsupported" ? prev : "idle"));
        recognitionRef.current = null;
      };
      recognitionRef.current = rec;
      rec.start();
      setVoiceState("listening");
    } catch {
      setVoiceState("idle");
      setVoiceNotice("Unable to start microphone capture. Please use text input.");
    }
  }

  function stopVoiceInput() {
    if (recognitionRef.current) {
      recognitionRef.current.stop();
    }
    setVoiceState("idle");
    setInterimTranscript("");
  }

  function cancelVoiceInput() {
    cancelledVoiceRef.current = true;
    if (recognitionRef.current) {
      recognitionRef.current.abort();
      recognitionRef.current = null;
    }
    setQuery(voiceBaseQueryRef.current);
    setInterimTranscript("");
    setVoiceState("idle");
    setVoiceNotice("Voice input cancelled.");
  }

  function stopSpeechPlayback() {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeechState(ttsSupported ? "idle" : "unsupported");
  }

  function speakText(text: string) {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      setTtsSupported(false);
      setSpeechState("unsupported");
      setSpeechError("Text-to-speech playback is not supported in this browser.");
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
      setSpeechError("Unable to start speech playback.");
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim() || loadingTools || submitting) return;
    if (voiceState === "listening") {
      stopVoiceInput();
    }
    stopSpeechPlayback();
    setSubmitting(true);
    setError(null);
    setConfirmResult(null);
    try {
      const res = await api.queryAssistant({ workflow, query: query.trim() });
      setResponse(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Assistant request failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirmProposal(confirmed: boolean) {
    if (!response?.proposed_action || confirming) return;
    setConfirming(true);
    setError(null);
    try {
      const res = await api.confirmAssistantProposal(
        response.proposed_action.proposal_uid,
        confirmed
      );
      setConfirmResult(res);
      setResponse({
        ...response,
        proposed_action: {
          ...response.proposed_action,
          status: res.status,
        },
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to process action proposal.");
    } finally {
      setConfirming(false);
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">
              Staffline Workforce Copilot
            </h1>
            <p className="text-sm text-slate-600">
              Permission-checked operational copilot grounded in verified Staffline records,
              Workforce Risk Radar, What-If simulations, and authorized policies.
            </p>
          </div>
        </div>

        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <form
              onSubmit={handleSubmit}
              className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
            >
              <div className="space-y-4">
                <div>
                  <label
                    htmlFor="assistant-workflow"
                    className="block text-sm font-medium text-slate-700"
                  >
                    Workflow
                  </label>
                  <select
                    id="assistant-workflow"
                    value={workflow}
                    onChange={(e) => setWorkflow(e.target.value as AssistantWorkflowType)}
                    className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none"
                  >
                    {visibleWorkflows.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                  <p className="mt-1 text-xs text-slate-500">
                    {visibleWorkflows.find((w) => w.value === workflow)?.description}
                  </p>
                </div>

                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <label
                      htmlFor="assistant-query"
                      className="block text-sm font-medium text-slate-700"
                    >
                      Question or Request (Editable Transcript)
                    </label>
                    <div className="flex flex-wrap items-center gap-2">
                      {voiceState === "listening" ? (
                        <>
                          <button
                            type="button"
                            onClick={stopVoiceInput}
                            className="rounded border border-teal-700 bg-teal-50 px-2.5 py-1 text-xs font-medium text-teal-800 hover:bg-teal-100"
                          >
                            Stop Recording
                          </button>
                          <button
                            type="button"
                            onClick={cancelVoiceInput}
                            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          >
                            Cancel Voice
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={startVoiceInput}
                          disabled={!voiceSupported || submitting}
                          className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {voiceSupported ? "Start Voice Input" : "Voice Input Unsupported"}
                        </button>
                      )}
                    </div>
                  </div>
                  <textarea
                    id="assistant-query"
                    rows={3}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Ask about your upcoming shifts, leave balance, department pending approvals, or workplace policies..."
                    className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none"
                  />
                  <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="text-slate-500">
                      Voice status:{" "}
                      <strong className="font-medium text-slate-700">{voiceState}</strong>
                      {interimTranscript ? ` · Hearing: "${interimTranscript}"` : ""}
                    </span>
                    <span className="text-slate-500">
                      Explicit click required; no background recording or raw audio storage.
                    </span>
                  </div>
                  {voiceNotice && (
                    <p role="status" className="mt-1.5 text-xs text-amber-800">
                      {voiceNotice}
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {(user?.role === "STAFF"
                    ? [
                        "Show my upcoming shifts and leave",
                        "What is my credential readiness?",
                        "Which policy governs hand hygiene?",
                      ]
                    : [
                        "What requires my attention today?",
                        "What is the current readiness of my department?",
                        "What would happen if a staff member became unavailable?",
                        "What changed in the department recently?",
                      ]
                  ).map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => setQuery(prompt)}
                      className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-100"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>

                <div className="flex items-center justify-between gap-3">
                  <span className="text-xs text-slate-500">
                    Bounded to at most 3 server-authorized tool calls per request.
                  </span>
                  <button
                    type="submit"
                    disabled={loadingTools || submitting || query.trim().length < 2}
                    className="rounded-md bg-teal-700 px-4 py-2 text-sm font-medium text-white hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {submitting ? "Running workflow..." : "Run Assistant"}
                  </button>
                </div>
              </div>
            </form>

            {error && (
              <div
                role="alert"
                className="rounded-md border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
              >
                {error}
              </div>
            )}

            {response && (
              <div className="space-y-4">
                <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ${
                          response.status === "ANSWERED"
                            ? "bg-emerald-50 text-emerald-700"
                            : response.status === "CONFLICTING_EVIDENCE"
                              ? "bg-amber-50 text-amber-800"
                              : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {response.status}
                      </span>
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                        Mode: {response.generation_mode}
                      </span>
                    </div>
                    {response.fallback_reason && (
                      <span className="text-xs text-amber-700">
                        Fallback: {response.fallback_reason}
                      </span>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                      Assistant Summary (Synthesis)
                    </h2>
                    <div className="flex flex-wrap items-center gap-2">
                      {speechState === "speaking" ? (
                        <button
                          type="button"
                          onClick={stopSpeechPlayback}
                          className="rounded border border-rose-300 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-800 hover:bg-rose-100"
                        >
                          Stop Speaking
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => speakText(response.answer)}
                            disabled={!ttsSupported}
                            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            {ttsSupported ? "Read Response" : "Speech Playback Unsupported"}
                          </button>
                          {ttsSupported && (
                            <button
                              type="button"
                              onClick={() => speakText(response.answer)}
                              className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                            >
                              Replay
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                  {speechError && (
                    <p role="status" className="mt-1 text-xs text-rose-700">
                      {speechError}
                    </p>
                  )}
                  <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
                    {response.answer}
                  </p>
                </div>

                {response.proposed_action && (
                  <div className="rounded-lg border border-amber-300 bg-amber-50 p-5 shadow-sm">
                    <div className="flex items-start justify-between gap-4">
                      <div>
                        <span className="inline-flex rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                          Action Proposal ({response.proposed_action.status})
                        </span>
                        <h3 className="mt-2 text-sm font-semibold text-slate-900">
                          {response.proposed_action.action_type}
                        </h3>
                        <p className="mt-1 text-sm text-slate-700">
                          {response.proposed_action.summary}
                        </p>
                      </div>
                    </div>

                    {response.proposed_action.status === "PROPOSED" && (
                      <div className="mt-4 flex gap-3">
                        <button
                          type="button"
                          disabled={confirming}
                          onClick={() => handleConfirmProposal(true)}
                          className="rounded-md bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800 disabled:opacity-50"
                        >
                          {confirming ? "Processing..." : "Confirm & Execute"}
                        </button>
                        <button
                          type="button"
                          disabled={confirming}
                          onClick={() => handleConfirmProposal(false)}
                          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                        >
                          Decline
                        </button>
                      </div>
                    )}

                    {confirmResult && (
                      <div className="mt-3 rounded border border-slate-200 bg-white p-3 text-xs text-slate-700">
                        <span className="font-semibold">Decision recorded:</span>{" "}
                        {confirmResult.status} — {JSON.stringify(confirmResult.result)}
                      </div>
                    )}
                  </div>
                )}

                <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                  <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                    Verified Records (Tool Execution Evidence)
                  </h2>
                  {response.tools_executed.length === 0 ? (
                    <p className="mt-2 text-sm text-slate-500">No tools were executed.</p>
                  ) : (
                    <div className="mt-3 space-y-3">
                      {response.tools_executed.map((tool, idx) => (
                        <div
                          key={`${tool.tool_name}-${idx}`}
                          className="rounded-md border border-slate-200 bg-slate-50 p-3"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-xs font-semibold text-slate-800">
                              {tool.tool_name}
                            </span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                                tool.status === "OK"
                                  ? "bg-emerald-100 text-emerald-800"
                                  : "bg-rose-100 text-rose-800"
                              }`}
                            >
                              {tool.status}
                            </span>
                          </div>
                          <p className="mt-1 text-xs text-slate-600">{tool.summary}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {response.citations.length > 0 && (
                  <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                    <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                      Policy Citations
                    </h2>
                    <div className="mt-3 space-y-2">
                      {response.citations.map((cit, idx) => (
                        <div
                          key={`${cit.chunk_id ?? "cit"}-${idx}`}
                          className="rounded border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700"
                        >
                          <div className="font-semibold text-slate-900">
                            {cit.document_title ?? "Policy Document"}{" "}
                            {cit.version_number ? `(v${cit.version_number})` : ""}
                            {cit.page_number ? ` · Page ${cit.page_number}` : ""}
                            {cit.section_title ? ` · ${cit.section_title}` : ""}
                          </div>
                          {cit.excerpt && <p className="mt-1 text-slate-600">{cit.excerpt}</p>}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          <aside className="space-y-4">
            {dailyBrief && (
              <div className="rounded-lg border border-teal-200 bg-teal-50/40 p-5 shadow-sm">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-slate-900">
                    Daily Workforce Brief ({dailyBrief.department})
                  </h2>
                  <span className="rounded-full bg-teal-100 px-2 py-0.5 text-xs font-semibold text-teal-800">
                    {dailyBrief.readiness_score}/100
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-600">
                  {dailyBrief.critical_risks_count} high-severity risk(s) ·{" "}
                  {dailyBrief.confirmed_conflicts_count} confirmed conflict(s)
                </p>
                {dailyBrief.recommended_next_actions.length > 0 && (
                  <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-slate-700">
                    {dailyBrief.recommended_next_actions.slice(0, 3).map((act, i) => (
                      <li key={i}>{act}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-sm font-semibold text-slate-900">Authorized Tool Registry</h2>
              <p className="mt-1 text-xs text-slate-500">
                Tools available to your role ({user?.role}). Server authorization is enforced on
                every invocation.
              </p>
              {loadingTools ? (
                <p className="mt-3 text-xs text-slate-500">Loading tools...</p>
              ) : (
                <ul className="mt-3 space-y-2.5">
                  {tools.map((tool) => (
                    <li
                      key={tool.name}
                      className="rounded border border-slate-100 bg-slate-50 p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-medium text-slate-800">{tool.name}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            tool.authorized
                              ? "bg-emerald-100 text-emerald-800"
                              : "bg-slate-200 text-slate-600"
                          }`}
                        >
                          {tool.authorized ? "Allowed" : "Restricted"}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-600">{tool.description}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </aside>
        </div>
      </div>
    </AppShell>
  );
}
