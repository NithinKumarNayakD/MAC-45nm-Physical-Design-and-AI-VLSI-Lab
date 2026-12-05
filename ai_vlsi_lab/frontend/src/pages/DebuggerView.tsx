import React, { useEffect, useState } from "react";
import { AlertTriangle, Bot, CheckCircle2, History, Play, RotateCcw, Sparkles, Undo2, Wrench, XCircle } from "lucide-react";
import { api } from "../api";
import { DiffViewer } from "../components/DiffViewer";
import { MonacoRtlEditor } from "../components/MonacoRtlEditor";
import type { AgentRunRecord, CodeVersion, NavSection, Project, RealAIDiagnosis } from "../types";

interface DebuggerViewProps {
  project: Project;
  aiDiagnosis: RealAIDiagnosis | null;
  onAiDiagnosisChange: (d: RealAIDiagnosis | null) => void;
  onProjectReplaced: (p: Project) => void;
  onNavigate: (s: NavSection) => void;
}

export const DebuggerView: React.FC<DebuggerViewProps> = ({ project, onProjectReplaced, onNavigate }) => {
  const [reqs, setReqs] = useState(project.design_requirements || "");
  const [expOut, setExpOut] = useState(project.expected_output || "");
  const [maxRetries, setMaxRetries] = useState(5);
  const [runs, setRuns] = useState<AgentRunRecord[]>([]);
  const [activeRun, setActiveRun] = useState<AgentRunRecord | null>(null);
  const [versions, setVersions] = useState<CodeVersion[]>([]);
  const [busy, setBusy] = useState(false);

  const loadData = async () => {
    try {
      const [r, v] = await Promise.all([api.listAgentRuns(project.id), api.listVersions(project.id)]);
      setRuns(r);
      setActiveRun(r[0] || null);
      setVersions(v);
    } catch {
      /* ignore */
    }
  };

  useEffect(() => {
    setReqs(project.design_requirements || "");
    setExpOut(project.expected_output || "");
    loadData();
  }, [project.id]);

  const handleRunAutonomous = async (mode: "autonomous" | "interactive") => {
    setBusy(true);
    try {
      await api.updateProject(project.id, { design_requirements: reqs, expected_output: expOut });
      const res = await api.startAgentRun(project.id, {
        mode,
        max_retries: maxRetries,
        auto_apply_verified: false,
        wait: true,
      });
      setActiveRun(res);
      await loadData();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <Bot className="w-5 h-5 text-purple-400" /> Universal AI Agent — Autonomous Debug History
          </h1>
          <p className="text-xs text-slate-400">
            Powered by the single central AI VLSI agent with real Icarus Verilog, VVP simulation, retry loops, and recoverable code history.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 text-xs text-slate-300">
            <span>Max Retries:</span>
            <select
              value={maxRetries}
              onChange={(e) => setMaxRetries(Number(e.target.value))}
              className="px-2 py-1.5 rounded-lg bg-[#090d16] border border-[#23334d] text-slate-100"
            >
              {[1, 2, 3, 5, 8, 10].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>
          <button
            onClick={() => handleRunAutonomous("interactive")}
            disabled={busy}
            className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-purple-500/20 hover:bg-purple-500/30 border border-purple-500/40 text-purple-200 text-xs font-semibold"
          >
            <Sparkles className="w-4 h-4" /> Debug Once
          </button>
          <button
            onClick={() => handleRunAutonomous("autonomous")}
            disabled={busy}
            className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 text-xs font-bold disabled:opacity-50"
          >
            <Bot className="w-4 h-4" /> {busy ? "Agent Running..." : "Debug, Correct & Verify Automatically"}
          </button>
          <button
            onClick={() => onNavigate("RTL Editor")}
            className="px-3 py-2 rounded-lg bg-[#162135] hover:bg-[#1e2d48] border border-[#283b5c] text-xs font-medium text-slate-200"
          >
            Open 4-Pane RTL Workbench
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4">
        <div>
          <label className="block text-xs font-semibold text-slate-300 mb-1">Design Requirements</label>
          <textarea
            rows={2}
            value={reqs}
            onChange={(e) => setReqs(e.target.value)}
            className="w-full p-2.5 rounded-lg bg-[#090e18] border border-[#23334d] text-xs text-slate-200"
          />
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-300 mb-1">Expected Outputs</label>
          <textarea
            rows={2}
            value={expOut}
            onChange={(e) => setExpOut(e.target.value)}
            className="w-full p-2.5 rounded-lg bg-[#090e18] border border-[#23334d] text-xs font-mono text-slate-200"
          />
        </div>
      </div>

      {activeRun && (
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-bold text-slate-100">
              <span>Run #{activeRun.id} ({activeRun.mode})</span>
              <span
                className={`px-2 py-0.5 rounded text-xs ${
                  activeRun.status === "Verified"
                    ? "bg-emerald-500/20 text-emerald-300"
                    : activeRun.status === "Needs User Input"
                      ? "bg-amber-500/20 text-amber-300"
                      : "bg-rose-500/20 text-rose-300"
                }`}
              >
                {activeRun.status}
              </span>
              <span className="text-xs font-normal text-slate-400">
                Attempts: {activeRun.attempts_used}/{activeRun.max_retries}
              </span>
            </div>
            <div className="flex items-center gap-2">
              {activeRun.final_report?.has_changes && activeRun.status !== "Rejected" && (
                <>
                  <button
                    onClick={async () => {
                      const res = await api.applyAgentRun(project.id, activeRun.id, true);
                      onProjectReplaced(res.project);
                      await loadData();
                    }}
                    className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Apply AI Fix
                  </button>
                  <button
                    onClick={async () => {
                      await api.rejectAgentRun(project.id, activeRun.id);
                      await loadData();
                    }}
                    className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-500/20 border border-rose-500/40 text-rose-200 text-xs"
                  >
                    <XCircle className="w-3.5 h-3.5" /> Reject Fix
                  </button>
                </>
              )}
              <button
                onClick={async () => {
                  const res = await api.undoVersion(project.id);
                  onProjectReplaced(res.project);
                  await loadData();
                }}
                className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#162135] text-slate-200 text-xs"
              >
                <Undo2 className="w-3.5 h-3.5" /> Undo
              </button>
              <button
                onClick={async () => {
                  const res = await api.revertOriginal(project.id);
                  onProjectReplaced(res.project);
                  await loadData();
                }}
                className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#162135] text-slate-200 text-xs"
              >
                <RotateCcw className="w-3.5 h-3.5" /> Revert Original
              </button>
            </div>
          </div>

          {activeRun.final_report?.error_message && (
            <div className="rounded-lg bg-amber-500/10 border border-amber-500/35 p-3 text-xs text-amber-200 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" /> {activeRun.final_report.error_message}
            </div>
          )}

          {activeRun.final_report?.root_cause && (
            <div className="text-xs text-slate-200 space-y-1">
              <div><strong>Root Cause:</strong> {activeRun.final_report.root_cause}</div>
              <div>{activeRun.final_report.simple_explanation}</div>
            </div>
          )}

          {activeRun.final_report?.has_changes && (
            <DiffViewer
              originalCode={activeRun.original_snapshot.rtl_code}
              correctedCode={activeRun.working_snapshot.rtl_code}
              unifiedDiff={activeRun.final_report.unified_diff}
              changedLines={activeRun.final_report.changed_lines}
              relevantLines={activeRun.final_report.relevant_lines}
            />
          )}

          {activeRun.tool_calls && activeRun.tool_calls.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
                <Wrench className="w-3.5 h-3.5 text-sky-400" /> Controlled Tool Execution Trace
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {activeRun.tool_calls.map((t, idx) => (
                  <div key={idx} className="rounded bg-[#090d16] border border-[#1d2b42] p-2 text-xs">
                    <span className="font-mono text-sky-300 font-semibold">{t.tool}</span>:{" "}
                    <span className="text-slate-300">{t.summary}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-2">
          <div className="text-xs font-bold uppercase text-slate-400">Saved Project RTL ({project.rtl_filename})</div>
          <MonacoRtlEditor value={project.rtl_code} filename={project.rtl_filename} onChange={() => {}} readOnly height="240px" />
        </div>
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-2">
          <div className="text-xs font-bold uppercase text-slate-400 flex items-center gap-1.5">
            <History className="w-3.5 h-3.5 text-sky-400" /> Autonomous Runs ({runs.length}) &amp; Backups ({versions.length})
          </div>
          <div className="space-y-1.5 max-h-60 overflow-y-auto text-xs">
            {runs.map((r) => (
              <button
                key={r.id}
                onClick={() => setActiveRun(r)}
                className={`w-full text-left rounded-lg border p-2 ${
                  activeRun?.id === r.id ? "bg-sky-500/15 border-sky-500/40" : "bg-[#090d16] border-[#1c283e]"
                }`}
              >
                <div className="flex justify-between font-semibold">
                  <span className="text-slate-200">
                    Run #{r.id} · {r.mode}
                  </span>
                  <span className={r.status === "Verified" ? "text-emerald-300" : "text-amber-300"}>{r.status}</span>
                </div>
                <div className="text-[11px] text-slate-400 truncate">
                  {r.final_report?.root_cause || r.verification?.details || ""}
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
