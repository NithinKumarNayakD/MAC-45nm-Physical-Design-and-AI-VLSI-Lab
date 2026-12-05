import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Cpu,
  FileCode2,
  GitCompare,
  History,
  MessageSquare,
  Play,
  Plus,
  RotateCcw,
  Save,
  Send,
  Sparkles,
  Terminal,
  Trash2,
  Undo2,
  Upload,
  Wand2,
  Wrench,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import { DiffViewer } from "../components/DiffViewer";
import { formatVerilogText, MonacoRtlEditor } from "../components/MonacoRtlEditor";
import { WaveformViewer } from "../components/WaveformViewer";
import type {
  AgentChatMessage,
  AgentRunRecord,
  CodeVersion,
  CompilerMarker,
  NavSection,
  Project,
  ProjectFileItem,
  RealAIDiagnosis,
  SimulationResponse,
} from "../types";

interface RtlEditorViewProps {
  project: Project;
  simResponse: SimulationResponse | null;
  aiDiagnosis: RealAIDiagnosis | null;
  onAiDiagnosisChange: (d: RealAIDiagnosis | null) => void;
  onSave: (fields: Partial<Project>) => Promise<void>;
  onProjectReplaced: (p: Project) => void;
  onCompile: () => Promise<any>;
  onSimulate: () => Promise<SimulationResponse>;
  onExplain: () => Promise<any>;
  onNavigate: (s: NavSection) => void;
}

type BottomTab = "compiler" | "simulation" | "diff" | "waveforms" | "tools_history";

const STATUS_STYLE: Record<string, string> = {
  Verified: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  "Needs User Input": "bg-amber-500/15 text-amber-300 border-amber-500/40",
  Failed: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  "No Errors": "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  "Error Detected": "bg-rose-500/15 text-rose-300 border-rose-500/40",
  "Correction Ready": "bg-purple-500/15 text-purple-300 border-purple-500/40",
};

function extractModulesFromSources(rtl: string, extras: ProjectFileItem[]): string[] {
  const mods: string[] = [];
  const re = /\bmodule\s+([A-Za-z_][A-Za-z0-9_$]*)/g;
  const scan = (txt: string) => {
    let m: RegExpExecArray | null;
    while ((m = re.exec(txt)) !== null) {
      if (!mods.includes(m[1])) mods.push(m[1]);
    }
  };
  scan(rtl || "");
  extras.filter((e) => e.role === "rtl").forEach((e) => scan(e.code || ""));
  return mods;
}

export const RtlEditorView: React.FC<RtlEditorViewProps> = ({
  project,
  simResponse,
  onSave,
  onProjectReplaced,
  onCompile,
  onSimulate,
  onNavigate,
}) => {
  // Editable project state
  const [projectName, setProjectName] = useState(project.name);
  const [rtlCode, setRtlCode] = useState(project.rtl_code);
  const [tbCode, setTbCode] = useState(project.tb_code);
  const [extraFiles, setExtraFiles] = useState<ProjectFileItem[]>(project.extra_files || []);
  const [topModule, setTopModule] = useState(project.top_module || "");
  const [designReqs, setDesignReqs] = useState(project.design_requirements || "");
  const [expectedOutput, setExpectedOutput] = useState(project.expected_output || "");

  // Active editor target: "primary" | "tb" | extra filename
  const [activeTarget, setActiveTarget] = useState<string>("primary");
  const [studioMode, setStudioMode] = useState<"manual" | "prompt">("manual");
  const [promptText, setPromptText] = useState("");
  const [promptAutoGen, setPromptAutoGen] = useState(true);
  const [promptAutoVerify, setPromptAutoVerify] = useState(true);
  const [hdlStandard, setHdlStandard] = useState<"auto" | "verilog" | "sv">("auto");
  const [promptErrMsg, setPromptErrMsg] = useState("");
  const [autoCheck, setAutoCheck] = useState(true);
  const [autoApplyVerified, setAutoApplyVerified] = useState(true);
  const [autoOpenFpga, setAutoOpenFpga] = useState(true);
  const [fpgaCountdownTimer, setFpgaCountdownTimer] = useState<number | null>(null);
  const [maxRetries, setMaxRetries] = useState<number>(5);

  const [inlineConnectOpen, setInlineConnectOpen] = useState(false);
  const [quickProv, setQuickProv] = useState("gemini");
  const [quickModel, setQuickModel] = useState("gemini-2.5-flash");
  const [quickKey, setQuickKey] = useState("");
  const [quickOllama, setQuickOllama] = useState("http://127.0.0.1:11434");
  const [quickMsg, setQuickMsg] = useState("");

  // Real tool & single-agent status
  const [agentStatus, setAgentStatus] = useState<string>("Ready");
  const [aiStatusInfo, setAiStatusInfo] = useState<any>(null);
  const [markers, setMarkers] = useState<CompilerMarker[]>([]);
  const [compilerLog, setCompilerLog] = useState("Ready — edit Verilog or click Run Verification / DEBUG WITH AI.");
  const [simLog, setSimLog] = useState("");
  const [verdictCard, setVerdictCard] = useState<{
    compilation: string;
    simulation: string;
    passed: number;
    failed: number;
    verification: string;
    details: string;
    cases?: { line: string; passed: boolean; summary: string }[];
  }>({
    compilation: "NOT_RUN",
    simulation: "NOT_RUN",
    passed: 0,
    failed: 0,
    verification: "INCOMPLETE",
    details: "Run verification or autonomous AI debugging to verify with Icarus Verilog & VVP.",
  });

  // Active run, versions, chat
  const [activeRun, setActiveRun] = useState<AgentRunRecord | null>(null);
  const [versions, setVersions] = useState<CodeVersion[]>([]);
  const [chatMessages, setChatMessages] = useState<AgentChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [pendingChatPatch, setPendingChatPatch] = useState<{
    corrected_rtl?: string | null;
    corrected_tb?: string | null;
    unified_diff?: string;
  } | null>(null);

  const [bottomTab, setBottomTab] = useState<BottomTab>("compiler");
  const [busy, setBusy] = useState(false);
  const [addFileOpen, setAddFileOpen] = useState(false);
  const [newFilename, setNewFilename] = useState("");

  const uploadRef = useRef<HTMLInputElement | null>(null);
  const pollRef = useRef<number | null>(null);
  const debounceRef = useRef<number | null>(null);
  const promptDebounceRef = useRef<number | null>(null);
  const lastGeneratedPromptRef = useRef<string>("");
  const skipDebounce = useRef(false);

  const discoveredModules = useMemo(() => extractModulesFromSources(rtlCode, extraFiles), [rtlCode, extraFiles]);

  const stopPolling = () => {
    if (pollRef.current) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  useEffect(() => {
    stopPolling();
    skipDebounce.current = true;
    setProjectName(project.name);
    setRtlCode(project.rtl_code);
    setTbCode(project.tb_code);
    setExtraFiles(project.extra_files || []);
    setTopModule(project.top_module || "");
    setDesignReqs(project.design_requirements || "");
    setExpectedOutput(project.expected_output || "");
    setActiveTarget("primary");
    setMarkers([]);
    setPendingChatPatch(null);
    setAgentStatus("Ready");

    api
      .getAiSettings()
      .then((cfg) => {
        setAiStatusInfo(cfg);
        if (cfg.provider && cfg.provider !== "unconfigured") setQuickProv(cfg.provider);
        if (cfg.model_name) setQuickModel(cfg.model_name);
        if (cfg.ollama_url) setQuickOllama(cfg.ollama_url);
      })
      .catch(() => {});
    api
      .getProject(project.id)
      .then((res: any) => {
        setVersions(res.versions || []);
        setChatMessages(res.chat_messages || []);
        const runs: AgentRunRecord[] = res.agent_runs || [];
        if (runs.length > 0) {
          setActiveRun(runs[0]);
          if (runs[0].verification?.verification) {
            setVerdictCard({
              compilation: runs[0].verification.compilation || "NOT_RUN",
              simulation: runs[0].verification.simulation || "NOT_RUN",
              passed: runs[0].verification.passed_count || 0,
              failed: runs[0].verification.failed_count || 0,
              verification: runs[0].verification.verification || "INCOMPLETE",
              details: runs[0].verification.details || "",
              cases: runs[0].verification.case_results || [],
            });
          }
        } else {
          setActiveRun(null);
        }
      })
      .catch(() => {});

    return () => stopPolling();
  }, [project.id]);

  // Persist current editor fields before backend operations
  const persistCurrent = async (
    nextRtl = rtlCode,
    nextTb = tbCode,
    nextExtras = extraFiles,
    nextTop = topModule,
    nextReqs = designReqs,
    nextExp = expectedOutput,
    nextName = projectName
  ) => {
    await onSave({
      name: nextName.trim() || project.name,
      rtl_code: nextRtl,
      tb_code: nextTb,
      extra_files: nextExtras,
      top_module: nextTop || discoveredModules[0] || "",
      design_requirements: nextReqs,
      expected_output: nextExp,
    });
  };

  // Debounced background syntax compilation on edits (never calls AI automatically per keystroke)
  useEffect(() => {
    if (!autoCheck) return;
    if (skipDebounce.current) {
      skipDebounce.current = false;
      return;
    }
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(async () => {
      if (busy) return;
      setAgentStatus("Compiling RTL");
      try {
        await persistCurrent();
        const res = await onCompile();
        setMarkers(res.markers || []);
        if (res.compile.success) {
          setAgentStatus("No Errors");
          setCompilerLog(`[iverilog] Clean compile (${res.compile.duration_ms} ms) for top module \`${topModule || discoveredModules[0] || "auto"}\`.`);
        } else {
          setAgentStatus("Error Detected");
          setCompilerLog(`[iverilog] Compilation failed:\n${res.compile.stderr || res.compile.stdout}`);
          setVerdictCard((v) => ({
            ...v,
            compilation: "FAIL",
            simulation: "NOT_RUN",
            verification: "FAILED",
            details: "Compiler syntax/elaboration error detected.",
          }));
        }
      } catch {
        setAgentStatus("Ready");
      }
    }, 1100);
    return () => {
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
    };
  }, [rtlCode, tbCode, extraFiles, topModule, autoCheck]);

  // Debounced auto-generation in Mode B as soon as the user pauses typing a prompt (1.5s)
  useEffect(() => {
    if (studioMode !== "prompt" || !promptAutoGen) return;
    const trimmed = promptText.trim();
    if (trimmed.length < 5 || trimmed === lastGeneratedPromptRef.current || busy) return;
    if (promptDebounceRef.current) window.clearTimeout(promptDebounceRef.current);
    promptDebounceRef.current = window.setTimeout(() => {
      handleGeneratePromptRtl(trimmed);
    }, 1500);
    return () => {
      if (promptDebounceRef.current) window.clearTimeout(promptDebounceRef.current);
    };
  }, [promptText, studioMode, promptAutoGen, busy]);

  // Real Run Verification (iverilog + vvp)
  const handleRunVerification = async () => {
    setBusy(true);
    setAgentStatus("Verifying");
    try {
      await persistCurrent();
      const res = await onSimulate();
      setMarkers(res.markers || []);
      const compOk = res.compile.success;
      const passed = res.verification.passed_count || 0;
      const failed = res.verification.failed_count || 0;
      const verLabel =
        res.verification.status === "PASS" && passed > 0 && failed === 0
          ? "VERIFIED"
          : res.verification.status === "INCONCLUSIVE"
            ? "INCOMPLETE"
            : "FAILED";

      setVerdictCard({
        compilation: compOk ? "PASS" : "FAIL",
        simulation: compOk && res.verification.simulation_ran ? "PASS" : "FAIL",
        passed,
        failed,
        verification: verLabel,
        details: res.verification.details || "",
        cases: res.verification.case_results || [],
      });
      setCompilerLog(
        compOk
          ? `[iverilog] PASS (${res.compile.duration_ms} ms)\n${res.compile.stderr || "(No warnings)"}`
          : `[iverilog] FAIL\n${res.compile.stderr || res.compile.stdout}`
      );
      setSimLog(res.run.stdout || res.run.stderr || "(No simulation output)");
      setAgentStatus(verLabel === "VERIFIED" ? "Verified" : "Failed");
      setBottomTab(verLabel === "VERIFIED" && res.vcd?.available ? "waveforms" : compOk ? "simulation" : "compiler");
      if (verLabel === "VERIFIED" && autoOpenFpga) {
        const t = window.setTimeout(() => {
          setFpgaCountdownTimer(null);
          onNavigate("FPGA Implementation");
        }, 1200);
        setFpgaCountdownTimer(t);
      }
    } catch (err: any) {
      setAgentStatus("Failed");
      setCompilerLog(err.message);
    } finally {
      setBusy(false);
    }
  };

  // Single Central AI Agent Execution (`interactive` = DEBUG WITH AI, `autonomous` = full multi-step retry loop)
  const launchAgentRun = async (mode: "interactive" | "autonomous", guidance = "") => {
    stopPolling();
    setBusy(true);
    setAgentStatus("Reading RTL");
    setPendingChatPatch(null);
    try {
      await persistCurrent();
      const initial = await api.startAgentRun(project.id, {
        mode,
        max_retries: maxRetries,
        user_guidance: guidance,
        auto_apply_verified: autoApplyVerified,
        wait: false,
      });
      setActiveRun(initial);
      setAgentStatus(initial.status);

      pollRef.current = window.setInterval(async () => {
        try {
          const latest = await api.getAgentRun(project.id, initial.id);
          setActiveRun(latest);
          setAgentStatus(latest.current_phase || latest.status);

          if (latest.verification?.compile_stderr !== undefined) {
            setCompilerLog(latest.verification.compile_stderr || "[iverilog] Compile clean.");
          }
          if (latest.verification?.sim_stdout !== undefined && latest.verification.sim_stdout !== "") {
            setSimLog(latest.verification.sim_stdout);
          }
          if (latest.verification?.markers) {
            setMarkers(latest.verification.markers);
          }
          if (latest.verification?.verification) {
            setVerdictCard({
              compilation: latest.verification.compilation || "NOT_RUN",
              simulation: latest.verification.simulation || "NOT_RUN",
              passed: latest.verification.passed_count || 0,
              failed: latest.verification.failed_count || 0,
              verification: latest.verification.verification || "INCOMPLETE",
              details: latest.verification.details || "",
              cases: latest.verification.case_results || [],
            });
          }

          const terminal = new Set(["Verified", "Failed", "Needs User Input", "Correction Ready", "Rejected"]);
          if (terminal.has(latest.status)) {
            stopPolling();
            setBusy(false);
            if (autoApplyVerified && latest.status === "Verified" && latest.working_snapshot) {
              const refreshed = await api.getProject(project.id);
              onProjectReplaced(refreshed.project);
              setRtlCode(refreshed.project.rtl_code);
              setTbCode(refreshed.project.tb_code);
              setExtraFiles(refreshed.project.extra_files || []);
              setVersions(refreshed.versions || []);
            }
            api.getAgentChat(project.id).then(setChatMessages).catch(() => {});
            api.listVersions(project.id).then(setVersions).catch(() => {});
            if (latest.final_report?.has_changes) {
              setBottomTab("diff");
            }
            if (latest.status === "Verified" && autoOpenFpga) {
              const t = window.setTimeout(() => {
                setFpgaCountdownTimer(null);
                onNavigate("FPGA Implementation");
              }, 1200);
              setFpgaCountdownTimer(t);
            }
          }
        } catch {
          /* continue polling briefly */
        }
      }, 450);
    } catch (err: any) {
      setBusy(false);
      setAgentStatus("Failed");
      setCompilerLog(err.message);
    }
  };

  // Apply proposed working copy to saved project (always saves backup first!)
  const handleGeneratePromptRtl = async (overridePrompt?: string) => {
    const cleanPrompt = (overridePrompt ?? promptText).trim();
    if (!cleanPrompt || busy) return;
    stopPolling();
    lastGeneratedPromptRef.current = cleanPrompt;
    setBusy(true);
    setPromptErrMsg("");
    setAgentStatus("Analyzing Requirements & Generating RTL...");
    try {
      const res = await api.generateRtl(project.id, {
        prompt: cleanPrompt,
        run_auto_debug: promptAutoVerify,
        max_retries: maxRetries,
        hdl_standard: hdlStandard,
        wait: false,
      });
      if (res.status === "NOT_CONFIGURED" || res.status === "FAILED") {
        const errTxt = res.error_message || "AI generation failed.";
        setAgentStatus(res.status === "NOT_CONFIGURED" ? "Disconnected" : "Failed");
        setPromptErrMsg(errTxt);
        setCompilerLog(errTxt);
        if (res.status === "NOT_CONFIGURED") {
          setInlineConnectOpen(true);
          setQuickMsg("Paste your API key (Gemini `AIza...` / OpenAI `sk-...` or Ollama URL) and click Save & Test.");
        }
        setBusy(false);
        return;
      }

      if (res.status === "PENDING" && res.run?.id) {
        const genRunId: number = res.run.id;
        setActiveRun(res.run);
        setAgentStatus(res.run.current_phase || "Generating RTL");

        pollRef.current = window.setInterval(async () => {
          try {
            const latest = await api.getAgentRun(project.id, genRunId);
            setActiveRun(latest);
            setAgentStatus(latest.current_phase || latest.status);

            if (latest.verification?.compile_stderr !== undefined) {
              setCompilerLog(latest.verification.compile_stderr || "[iverilog] Compile clean.");
            }
            if (latest.verification?.sim_stdout) {
              setSimLog(latest.verification.sim_stdout);
            }
            if (latest.verification?.markers) {
              setMarkers(latest.verification.markers);
            }
            if (latest.verification?.verification) {
              setVerdictCard({
                compilation: latest.verification.compilation || "NOT_RUN",
                simulation: latest.verification.simulation || "NOT_RUN",
                passed: latest.verification.passed_count || 0,
                failed: latest.verification.failed_count || 0,
                verification: latest.verification.verification || "INCOMPLETE",
                details: latest.verification.details || "",
                cases: latest.verification.case_results || [],
              });
            }

            const terminal = new Set(["Verified", "Failed", "Needs User Input", "Correction Ready", "Rejected"]);
            if (terminal.has(latest.status)) {
              stopPolling();
              setBusy(false);
              const refreshed = await api.getProject(project.id);
              const p: Project = refreshed.project;
              onProjectReplaced(p);
              skipDebounce.current = true;
              setRtlCode(p.rtl_code);
              setTbCode(p.tb_code);
              setExtraFiles(p.extra_files || []);
              setTopModule(p.top_module || "");
              setDesignReqs(p.design_requirements || "");
              setExpectedOutput(p.expected_output || "");
              setActiveTarget("primary");
              setVersions(refreshed.versions || []);
              api.getAgentChat(project.id).then(setChatMessages).catch(() => {});

              if (latest.status === "Failed") {
                const fErr = (latest.final_report as any)?.error_message || (latest as any)?.error_message || "";
                if (fErr) setPromptErrMsg(String(fErr));
              } else if (latest.status === "Needs User Input") {
                const q = (latest.final_report as any)?.question_for_user || "";
                if (q) setPromptErrMsg(`Agent needs clarification: ${q}`);
              } else if (latest.status === "Verified" && autoOpenFpga) {
                const t = window.setTimeout(() => {
                  setFpgaCountdownTimer(null);
                  onNavigate("FPGA Implementation");
                }, 1200);
                setFpgaCountdownTimer(t);
              }
            }
          } catch {
            /* continue polling */
          }
        }, 450);
        return;
      }

      const p: Project = res.project;
      onProjectReplaced(p);
      skipDebounce.current = true;
      setRtlCode(p.rtl_code);
      setTbCode(p.tb_code);
      setExtraFiles(p.extra_files || []);
      setTopModule(p.top_module || "");
      setDesignReqs(p.design_requirements || "");
      setExpectedOutput(p.expected_output || "");
      setActiveTarget("primary");

      if (res.run) {
        setActiveRun(res.run);
        setAgentStatus(res.run.status);
        if (res.run.verification) {
          const v = res.run.verification;
          setVerdictCard({
            compilation: v.compilation || "NOT_RUN",
            simulation: v.simulation || "NOT_RUN",
            passed: v.passed_count || 0,
            failed: v.failed_count || 0,
            verification: v.verification || "INCOMPLETE",
            details: v.details || "",
            cases: v.case_results || [],
          });
          setSimLog(v.sim_stdout || "");
          setCompilerLog(v.compile_stderr || "[iverilog] Compile PASS");
          setMarkers(v.markers || []);
        }
        if (res.run.status === "Verified" && autoOpenFpga) {
          const t = window.setTimeout(() => {
            setFpgaCountdownTimer(null);
            onNavigate("FPGA Implementation");
          }, 1200);
          setFpgaCountdownTimer(t);
        }
      } else {
        setAgentStatus("Ready");
      }
      api.getAgentChat(project.id).then(setChatMessages).catch(() => {});
      api.listVersions(project.id).then(setVersions).catch(() => {});
      setBusy(false);
    } catch (err: any) {
      setAgentStatus("Failed");
      setCompilerLog(err.message || "Generation failed.");
      setBusy(false);
    }
  };

  const handleApplyAgentFix = async () => {
    if (!activeRun) return;
    setBusy(true);
    setAgentStatus("Verifying");
    try {
      const res = await api.applyAgentRun(project.id, activeRun.id, true);
      onProjectReplaced(res.project);
      skipDebounce.current = true;
      setRtlCode(res.project.rtl_code);
      setTbCode(res.project.tb_code);
      setExtraFiles(res.project.extra_files || []);
      setVersions(res.versions || []);
      if (res.verification) {
        const v = res.verification;
        setVerdictCard({
          compilation: v.compilation_label,
          simulation: v.simulation_label,
          passed: v.passed_count,
          failed: v.failed_count,
          verification: v.verification_label,
          details: v.details,
          cases: v.case_results || [],
        });
        setSimLog(v.sim_stdout || "");
        setCompilerLog(v.compile_stderr || "[iverilog] Compile PASS");
        setMarkers(v.markers || []);
        setAgentStatus(v.verification_label === "VERIFIED" ? "Verified" : "Failed");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleRejectFix = async () => {
    if (!activeRun) return;
    await api.rejectAgentRun(project.id, activeRun.id);
    setActiveRun({ ...activeRun, status: "Rejected" });
    setPendingChatPatch(null);
    api.getAgentChat(project.id).then(setChatMessages).catch(() => {});
  };

  const handleUndo = async () => {
    const res = await api.undoVersion(project.id);
    skipDebounce.current = true;
    onProjectReplaced(res.project);
    setRtlCode(res.project.rtl_code);
    setTbCode(res.project.tb_code);
    setExtraFiles(res.project.extra_files || []);
    setVersions(res.versions || []);
    setAgentStatus("Ready");
  };

  const handleRevertOriginal = async () => {
    const res = await api.revertOriginal(project.id);
    skipDebounce.current = true;
    onProjectReplaced(res.project);
    setRtlCode(res.project.rtl_code);
    setTbCode(res.project.tb_code);
    setExtraFiles(res.project.extra_files || []);
    setVersions(res.versions || []);
    setAgentStatus("Ready");
  };

  const handleUploadFiles = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    if (files.length === 0) return;
    let nextRtl = rtlCode;
    let nextTb = tbCode;
    const nextExtras = [...extraFiles];

    for (const file of files) {
      const content = await file.text();
      if (file.name.toLowerCase().includes("tb") || file.name.toLowerCase().includes("testbench")) {
        nextTb = content;
        setActiveTarget("tb");
      } else if (file.name === project.rtl_filename || (!nextRtl.trim() && nextExtras.length === 0)) {
        nextRtl = content;
        setActiveTarget("primary");
      } else {
        const idx = nextExtras.findIndex((x) => x.filename === file.name);
        if (idx >= 0) nextExtras[idx] = { filename: file.name, code: content, role: "rtl" };
        else nextExtras.push({ filename: file.name, code: content, role: "rtl" });
        setActiveTarget(file.name);
      }
    }
    setRtlCode(nextRtl);
    setTbCode(nextTb);
    setExtraFiles(nextExtras);
    await persistCurrent(nextRtl, nextTb, nextExtras);
    e.target.value = "";
  };

  const handleAddExtraModule = async () => {
    const clean = newFilename.trim();
    if (!clean) return;
    const fname = clean.endsWith(".v") ? clean : `${clean}.v`;
    if (fname === project.rtl_filename || extraFiles.some((x) => x.filename === fname)) return;
    const stem = fname.replace(/\.v$/i, "").replace(/[^A-Za-z0-9_]/g, "_");
    const next = [
      ...extraFiles,
      {
        filename: fname,
        role: "rtl" as const,
        code: `module ${stem} (\n    input  wire clk,\n    input  wire a,\n    output wire y\n);\n    assign y = a;\nendmodule\n`,
      },
    ];
    setExtraFiles(next);
    setActiveTarget(fname);
    setNewFilename("");
    setAddFileOpen(false);
    await persistCurrent(rtlCode, tbCode, next);
  };

  const handleSendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatInput.trim() || busy) return;
    const msg = chatInput.trim();
    setChatInput("");
    setBusy(true);
    try {
      await persistCurrent();
      const res = await api.sendAgentChat(project.id, msg);
      const msgs = await api.getAgentChat(project.id);
      setChatMessages(msgs);
      if (res.proposed_patch) {
        setPendingChatPatch(res.proposed_patch);
        setBottomTab("diff");
      }
      if (res.status === "NOT_CONFIGURED") {
        setInlineConnectOpen(true);
        setQuickMsg("Paste your API key or Ollama URL and click Save & Test.");
      }
    } finally {
      setBusy(false);
    }
  };

  // Current editor content & markers based on selected file in explorer
  const activeEditorValue =
    activeTarget === "primary"
      ? rtlCode
      : activeTarget === "tb"
        ? tbCode
        : extraFiles.find((f) => f.filename === activeTarget)?.code || "";

  const activeEditorFilename =
    activeTarget === "primary" ? project.rtl_filename : activeTarget === "tb" ? project.tb_filename : activeTarget;

  const updateActiveEditorValue = (val: string) => {
    if (activeTarget === "primary") setRtlCode(val);
    else if (activeTarget === "tb") setTbCode(val);
    else setExtraFiles((prev) => prev.map((f) => (f.filename === activeTarget ? { ...f, code: val } : f)));
  };

  const activeMarkers = markers.filter((m) =>
    activeTarget === "tb" ? m.file === "tb" : activeTarget === "primary" ? m.file === "rtl" && m.filename === project.rtl_filename : m.filename === activeTarget
  );

  const vcdData = activeRun?.verification?.vcd?.available ? activeRun.verification.vcd : simResponse?.vcd;
  const activeReport = activeRun?.final_report;
  const activeWorking = activeRun?.working_snapshot;

  return (
    <div className="space-y-3">
      {/* Top Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#0e1523] border border-[#1d2b42] px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold text-slate-100">Universal AI RTL Debugger</span>
          <span
            className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
              STATUS_STYLE[agentStatus] || "bg-sky-500/15 text-sky-300 border-sky-500/40"
            }`}
          >
            {agentStatus}
          </span>
          <label className="flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer ml-1">
            <input type="checkbox" checked={autoCheck} onChange={(e) => setAutoCheck(e.target.checked)} className="accent-sky-400" />
            Live Compile
          </label>
          <div className="flex items-center gap-1 text-[11px] text-slate-400 ml-1">
            <span>Max Retries:</span>
            <select
              value={maxRetries}
              onChange={(e) => setMaxRetries(Number(e.target.value))}
              className="px-1.5 py-0.5 rounded bg-[#090d16] border border-[#23334d] text-slate-200"
            >
              {[1, 2, 3, 5, 8, 10].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>
          <label className="flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer">
            <input
              type="checkbox"
              checked={autoApplyVerified}
              onChange={(e) => setAutoApplyVerified(e.target.checked)}
              className="accent-purple-400"
            />
            Auto-Apply Fix
          </label>
          <label className="flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer">
            <input
              type="checkbox"
              checked={autoOpenFpga}
              onChange={(e) => setAutoOpenFpga(e.target.checked)}
              className="accent-emerald-400"
            />
            Auto-Open FPGA on Pass
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={() => persistCurrent().then(() => setAgentStatus("Saved"))}
            disabled={busy}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#162135] hover:bg-[#1e2d48] border border-[#283b5c] text-xs font-medium text-slate-200"
          >
            <Save className="w-3.5 h-3.5 text-sky-400" /> Save
          </button>
          <button
            onClick={() => updateActiveEditorValue(formatVerilogText(activeEditorValue))}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#162135] hover:bg-[#1e2d48] border border-[#283b5c] text-xs font-medium text-slate-200"
          >
            <Wand2 className="w-3.5 h-3.5 text-sky-300" /> Format
          </button>
          <button
            onClick={handleRunVerification}
            disabled={busy}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-xs font-semibold text-emerald-300"
          >
            <Play className="w-3.5 h-3.5" /> Run Verification
          </button>
          <button
            onClick={() => launchAgentRun("interactive")}
            disabled={busy}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-purple-500/20 hover:bg-purple-500/30 border border-purple-500/40 text-xs font-semibold text-purple-200"
          >
            <Sparkles className="w-3.5 h-3.5" /> DEBUG WITH AI
          </button>
          <button
            onClick={() => launchAgentRun("autonomous")}
            disabled={busy}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 text-xs font-bold"
          >
            <Bot className="w-3.5 h-3.5" /> Auto Debug &amp; Verify
          </button>
        </div>
      </div>

      {/* MODE A (Manual RTL) vs MODE B (Prompt-to-RTL) Studio Switcher */}
      <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-3 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex gap-1.5">
            <button
              onClick={() => setStudioMode("manual")}
              className={`px-3 py-1 rounded-lg text-xs font-semibold transition ${
                studioMode === "manual"
                  ? "bg-sky-500/20 text-sky-300 border border-sky-500/40"
                  : "text-slate-400 hover:text-slate-200 border border-transparent"
              }`}
            >
              Mode A — Manual RTL Coding
            </button>
            <button
              onClick={() => setStudioMode("prompt")}
              className={`px-3 py-1 rounded-lg text-xs font-semibold transition ${
                studioMode === "prompt"
                  ? "bg-purple-500/20 text-purple-200 border border-purple-500/40"
                  : "text-slate-400 hover:text-slate-200 border border-transparent"
              }`}
            >
              Mode B — Prompt-to-RTL (AI Generator)
            </button>
          </div>
          {fpgaCountdownTimer && (
            <div className="flex items-center gap-2 text-xs text-emerald-300">
              <span>RTL Verified! Opening FPGA Implementation Center...</span>
              <button
                onClick={() => {
                  window.clearTimeout(fpgaCountdownTimer);
                  setFpgaCountdownTimer(null);
                }}
                className="px-2 py-0.5 rounded bg-[#162135] text-slate-200 text-[11px]"
              >
                Stay Here
              </button>
            </div>
          )}
        </div>

        {studioMode === "prompt" && (
          <div className="space-y-2 pt-1 border-t border-[#1b273c]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] text-slate-300 font-semibold">
                Describe the hardware design — the single AI agent generates editable RTL + testbench inside this workspace:
              </span>
              <button
                onClick={() =>
                  setPromptText(
                    "Create an 8-bit signed multiplier using synthesizable Verilog. Include a testbench and verify positive, negative, zero and boundary-value cases."
                  )
                }
                className="text-[11px] text-sky-400 hover:underline"
              >
                Load Example Prompt (8-bit Signed Multiplier)
              </button>
            </div>
            <div className="flex flex-col md:flex-row gap-2">
              <textarea
                rows={2}
                value={promptText}
                onChange={(e) => setPromptText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    if (promptDebounceRef.current) window.clearTimeout(promptDebounceRef.current);
                    handleGeneratePromptRtl();
                  }
                }}
                placeholder="Type any Verilog design (e.g., full adder, 4-bit counter, SPI controller) — auto-generates as soon as you pause or press Enter..."
                className="flex-1 p-2.5 rounded-lg bg-[#090d16] border border-[#23334d] text-xs text-slate-100 focus:outline-none focus:border-purple-400"
              />
              <div className="flex flex-col justify-between gap-1.5 shrink-0">
                <div className="flex flex-wrap items-center gap-2.5">
                  <select
                    value={hdlStandard}
                    onChange={(e) => setHdlStandard(e.target.value as "auto" | "verilog" | "sv")}
                    title="Target HDL Standard"
                    className="px-2 py-1 rounded bg-[#090d16] border border-[#23334d] text-[11px] text-slate-200"
                  >
                    <option value="auto">HDL: Auto</option>
                    <option value="verilog">Verilog-2001 (.v)</option>
                    <option value="sv">SystemVerilog (.sv)</option>
                  </select>
                  <label className="flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={promptAutoGen}
                      onChange={(e) => setPromptAutoGen(e.target.checked)}
                      className="accent-sky-400"
                    />
                    Auto-generate on type
                  </label>
                  <label className="flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={promptAutoVerify}
                      onChange={(e) => setPromptAutoVerify(e.target.checked)}
                      className="accent-purple-400"
                    />
                    Auto-verify
                  </label>
                </div>
                <button
                  onClick={() => handleGeneratePromptRtl()}
                  disabled={busy || !promptText.trim()}
                  className="px-4 py-2 rounded-lg bg-purple-500 hover:bg-purple-400 disabled:opacity-45 text-slate-950 font-bold text-xs flex items-center justify-center gap-1.5"
                >
                  <Sparkles className="w-3.5 h-3.5" /> {busy ? "Generating RTL..." : "Generate & Verify RTL"}
                </button>
              </div>
            </div>
            {promptErrMsg && <div className="text-xs text-rose-300">{promptErrMsg}</div>}
          </div>
        )}
      </div>

      {/* 3-Column Workspace Row (LEFT File Tree + Specs | CENTER Monaco Editor | RIGHT Single AI Agent & Chat) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-3">
        {/* LEFT SIDE: File Tree, Multi-Module Upload, Top Module Selector, Design Spec & Expected Outputs */}
        <div className="xl:col-span-3 rounded-xl bg-[#0e1523] border border-[#1d2b42] p-3 flex flex-col gap-3">
          <div>
            <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1">Project Title</label>
            <input
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              onBlur={() => persistCurrent()}
              placeholder="Project Title"
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#090d16] border border-[#23334d] text-xs font-semibold text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">Project Files</span>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setAddFileOpen((v) => !v)}
                title="Add Verilog module file"
                className="p-1 rounded bg-[#152033] hover:bg-[#1e2d47] text-slate-300"
              >
                <Plus className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => uploadRef.current?.click()}
                title="Upload multiple .v files"
                className="p-1 rounded bg-[#152033] hover:bg-[#1e2d47] text-slate-300"
              >
                <Upload className="w-3.5 h-3.5" />
              </button>
              <input ref={uploadRef} type="file" multiple accept=".v,.sv" className="hidden" onChange={handleUploadFiles} />
            </div>
          </div>

          {addFileOpen && (
            <div className="flex gap-1">
              <input
                value={newFilename}
                onChange={(e) => setNewFilename(e.target.value)}
                placeholder="submodule.v"
                className="flex-1 px-2 py-1 rounded bg-[#090d16] border border-[#23334d] text-xs font-mono text-slate-100"
              />
              <button onClick={handleAddExtraModule} className="px-2 py-1 rounded bg-sky-500 text-slate-950 text-xs font-semibold">
                Add
              </button>
            </div>
          )}

          <div className="space-y-1 text-xs">
            <button
              onClick={() => setActiveTarget("primary")}
              className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-left ${
                activeTarget === "primary"
                  ? "bg-sky-500/15 text-sky-300 border border-sky-500/35"
                  : "text-slate-300 hover:bg-[#141f33]"
              }`}
            >
              <span className="flex items-center gap-2 truncate font-mono">
                <FileCode2 className="w-3.5 h-3.5 shrink-0 text-sky-400" />
                {project.rtl_filename}
              </span>
              <span className="text-[10px] text-slate-500">RTL</span>
            </button>

            {extraFiles.map((ef) => (
              <div key={ef.filename} className="flex items-center gap-1">
                <button
                  onClick={() => setActiveTarget(ef.filename)}
                  className={`flex-1 flex items-center justify-between px-2.5 py-1.5 rounded-lg text-left truncate ${
                    activeTarget === ef.filename
                      ? "bg-sky-500/15 text-sky-300 border border-sky-500/35"
                      : "text-slate-300 hover:bg-[#141f33]"
                  }`}
                >
                  <span className="flex items-center gap-2 truncate font-mono">
                    <FileCode2 className="w-3.5 h-3.5 shrink-0 text-indigo-400" />
                    {ef.filename}
                  </span>
                  <span className="text-[10px] text-slate-500">MOD</span>
                </button>
                <button
                  onClick={() => {
                    const next = extraFiles.filter((x) => x.filename !== ef.filename);
                    setExtraFiles(next);
                    if (activeTarget === ef.filename) setActiveTarget("primary");
                  }}
                  className="p-1 text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            ))}

            <button
              onClick={() => setActiveTarget("tb")}
              className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-left ${
                activeTarget === "tb"
                  ? "bg-sky-500/15 text-sky-300 border border-sky-500/35"
                  : "text-slate-300 hover:bg-[#141f33]"
              }`}
            >
              <span className="flex items-center gap-2 truncate font-mono">
                <FileCode2 className="w-3.5 h-3.5 shrink-0 text-amber-400" />
                {project.tb_filename}
              </span>
              <span className="text-[10px] text-slate-500">TB</span>
            </button>
          </div>

          <div className="pt-2 border-t border-[#1b273c] space-y-2 text-xs">
            <div>
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">Top Module</label>
              <select
                value={topModule || discoveredModules[0] || ""}
                onChange={(e) => setTopModule(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-[#090d16] border border-[#23334d] font-mono text-slate-100"
              >
                {discoveredModules.length === 0 && <option value="">(auto-detect)</option>}
                {discoveredModules.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">Design Description / Specs</label>
              <textarea
                rows={3}
                value={designReqs}
                onChange={(e) => setDesignReqs(e.target.value)}
                placeholder="Describe intended RTL behavior, widths, signed/unsigned arithmetic, reset..."
                className="w-full p-2 rounded-lg bg-[#090d16] border border-[#23334d] text-xs text-slate-200 focus:outline-none focus:border-sky-500"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">Expected Outputs</label>
              <textarea
                rows={2}
                value={expectedOutput}
                onChange={(e) => setExpectedOutput(e.target.value)}
                placeholder="e.g., For A=1111, B=0001 -> expected sum = 10000 (16)"
                className="w-full p-2 rounded-lg bg-[#090d16] border border-[#23334d] text-xs font-mono text-slate-200 focus:outline-none focus:border-sky-500"
              />
            </div>
          </div>
        </div>

        {/* CENTER: Monaco RTL Editor */}
        <div className="xl:col-span-5 rounded-xl bg-[#0e1523] border border-[#1d2b42] overflow-hidden flex flex-col">
          <div className="px-3 py-2 bg-[#111a2c] border-b border-[#1d2b42] flex items-center justify-between text-xs">
            <span className="font-mono text-sky-300 font-semibold">{activeEditorFilename}</span>
            <span className="text-[11px] text-slate-400">
              {activeEditorValue.split("\n").length} lines · {activeMarkers.length} markers
            </span>
          </div>
          <div className="p-2 flex-1 min-h-[440px]">
            <MonacoRtlEditor
              value={activeEditorValue}
              filename={activeEditorFilename}
              onChange={updateActiveEditorValue}
              markers={activeMarkers}
              height="440px"
            />
          </div>
        </div>

        {/* RIGHT SIDE: ONE Central AI Agent Diagnosis, Controls & Interactive Chat */}
        <div className="xl:col-span-4 rounded-xl bg-[#0e1523] border border-[#1d2b42] p-3 flex flex-col gap-3 max-h-[520px] overflow-y-auto">
          <div className="flex items-center justify-between border-b border-[#1b273c] pb-2">
            <div className="flex items-center gap-2">
              <Bot className="w-4 h-4 text-purple-400" />
              <span className="text-xs font-bold text-slate-100">Single AI VLSI Agent</span>
            </div>
            <button
              onClick={() => setInlineConnectOpen((v) => !v)}
              title="Toggle AI Provider Connection Settings"
              className={`text-[10px] px-2.5 py-0.5 rounded-full border transition ${
                aiStatusInfo?.connected || aiStatusInfo?.configured
                  ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/40"
                  : "bg-slate-800 text-slate-300 border-slate-600 hover:border-sky-500/50"
              }`}
            >
              {aiStatusInfo?.connected || aiStatusInfo?.configured
                ? `Connected · ${aiStatusInfo.provider}`
                : "Disconnected · Connect"}
            </button>
          </div>

          {inlineConnectOpen && (
            <div className="rounded-lg bg-[#090d16] border border-[#23334d] p-2.5 space-y-2 text-[11px]">
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={quickProv}
                  onChange={(e) => {
                    const p = e.target.value;
                    setQuickProv(p);
                    if (p === "gemini") setQuickModel("gemini-2.5-flash");
                    else if (p === "openai") setQuickModel("gpt-4o-mini");
                    else if (p === "ollama") setQuickModel("qwen2.5-coder:7b");
                  }}
                  className="px-2 py-1 rounded bg-[#0e1523] border border-[#23334d] text-slate-100"
                >
                  <option value="gemini">Google Gemini</option>
                  <option value="openai">OpenAI</option>
                  <option value="ollama">Local Ollama</option>
                </select>
                <input
                  value={quickModel}
                  onChange={(e) => setQuickModel(e.target.value)}
                  placeholder="Model"
                  className="px-2 py-1 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
                />
              </div>
              {quickProv === "ollama" ? (
                <input
                  value={quickOllama}
                  onChange={(e) => setQuickOllama(e.target.value)}
                  placeholder="http://127.0.0.1:11434"
                  className="w-full px-2 py-1 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
                />
              ) : (
                <input
                  type="password"
                  value={quickKey}
                  onChange={(e) => setQuickKey(e.target.value)}
                  placeholder="Paste API key (e.g. AIza... or sk-...)"
                  className="w-full px-2 py-1 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
                />
              )}
              <div className="flex items-center gap-2">
                <button
                  onClick={async () => {
                    setQuickMsg("");
                    try {
                      await api.setAiSettings({
                        provider: quickProv,
                        model_name: quickModel,
                        api_key: quickKey || undefined,
                        ollama_url: quickOllama,
                      });
                      setQuickKey("");
                      const t = await api.testAiSettings();
                      setAiStatusInfo(await api.getAiSettings());
                      setQuickMsg(t.message);
                      if (t.ok) setInlineConnectOpen(false);
                    } catch (err: any) {
                      setQuickMsg(err.message);
                    }
                  }}
                  className="px-2.5 py-1 rounded bg-sky-500 text-slate-950 font-bold"
                >
                  Save &amp; Test
                </button>
                <button onClick={() => setInlineConnectOpen(false)} className="text-slate-400 hover:text-slate-200">
                  Close
                </button>
              </div>
              {quickMsg && <div className="text-slate-300">{quickMsg}</div>}
            </div>
          )}

          {/* Real Objective Verification Card (from iverilog + vvp) */}
          <div className="rounded-lg bg-[#090d16] border border-[#1f2e47] p-2.5 text-xs space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold uppercase text-slate-400">Real Verification Verdict</span>
              <span
                className={`px-2 py-0.5 rounded font-bold text-[11px] ${
                  verdictCard.verification === "VERIFIED"
                    ? "bg-emerald-500/20 text-emerald-300"
                    : verdictCard.verification === "INCOMPLETE"
                      ? "bg-amber-500/20 text-amber-300"
                      : "bg-rose-500/20 text-rose-300"
                }`}
              >
                {verdictCard.verification}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-x-2 gap-y-1 text-[11px] font-mono">
              <span className="text-slate-400">
                Compilation: <strong className={verdictCard.compilation === "PASS" ? "text-emerald-300" : "text-rose-300"}>{verdictCard.compilation}</strong>
              </span>
              <span className="text-slate-400">
                Simulation: <strong className={verdictCard.simulation === "PASS" ? "text-emerald-300" : "text-slate-300"}>{verdictCard.simulation}</strong>
              </span>
              <span className="text-slate-400">
                Passed: <strong className="text-emerald-300">{verdictCard.passed}</strong>
              </span>
              <span className="text-slate-400">
                Failed: <strong className={verdictCard.failed > 0 ? "text-rose-300" : "text-slate-300"}>{verdictCard.failed}</strong>
              </span>
            </div>
            {verdictCard.details && <div className="text-[11px] text-slate-400">{verdictCard.details}</div>}
          </div>

          {/* Agent Diagnosis & Proposal Controls */}
          {activeRun && (
            <div className="rounded-lg bg-[#111a2d] border border-[#243656] p-2.5 text-xs space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-purple-200">
                  Run #{activeRun.id} ({activeRun.mode}) · {activeRun.attempts_used}/{activeRun.max_retries} fixes
                </span>
                <span className="text-[11px] text-slate-400">{activeRun.status}</span>
              </div>

              {activeReport?.error_message && (
                <div className="rounded bg-rose-500/10 border border-rose-500/30 p-2 text-[11px] text-rose-200">
                  {activeReport.error_message}
                </div>
              )}

              {activeReport?.question_for_user && (
                <div className="rounded bg-amber-500/10 border border-amber-500/30 p-2 text-[11px] text-amber-200">
                  <strong>Needs User Input:</strong> {activeReport.question_for_user}
                </div>
              )}

              {activeReport?.root_cause && (
                <div className="space-y-1 text-[11px]">
                  <div>
                    <span className="text-slate-400 font-semibold">Root Cause: </span>
                    <span className="text-slate-100">{activeReport.root_cause}</span>
                  </div>
                  {activeReport.simple_explanation && (
                    <div className="text-slate-300">{activeReport.simple_explanation}</div>
                  )}
                  {activeReport.why_it_works && (
                    <div className="text-emerald-300/90">Fix rationale: {activeReport.why_it_works}</div>
                  )}
                </div>
              )}

              {/* Required Control Buttons */}
              <div className="flex flex-wrap gap-1.5 pt-1">
                {activeReport?.has_changes && activeRun.status !== "Rejected" && (
                  <>
                    <button
                      onClick={handleApplyAgentFix}
                      disabled={busy}
                      className="flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-[11px]"
                    >
                      <CheckCircle2 className="w-3 h-3" /> Apply AI Fix
                    </button>
                    <button
                      onClick={handleApplyAgentFix}
                      disabled={busy}
                      className="px-2.5 py-1 rounded bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/40 text-sky-200 font-semibold text-[11px]"
                    >
                      Accept All Fixes
                    </button>
                    <button
                      onClick={handleRejectFix}
                      disabled={busy}
                      className="flex items-center gap-1 px-2 py-1 rounded bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-200 text-[11px]"
                    >
                      <XCircle className="w-3 h-3" /> Reject Fix
                    </button>
                  </>
                )}
                <button
                  onClick={handleUndo}
                  disabled={versions.length < 2}
                  className="flex items-center gap-1 px-2 py-1 rounded bg-[#18243b] hover:bg-[#223252] text-slate-200 text-[11px] disabled:opacity-40"
                >
                  <Undo2 className="w-3 h-3" /> Undo
                </button>
                <button
                  onClick={() => setBottomTab("diff")}
                  className="flex items-center gap-1 px-2 py-1 rounded bg-[#18243b] hover:bg-[#223252] text-slate-200 text-[11px]"
                >
                  <GitCompare className="w-3 h-3" /> Compare Changes
                </button>
              </div>
            </div>
          )}

          {/* Optional Vivado Workflow Handoff After Verification */}
          {verdictCard.verification === "VERIFIED" && (
            <button
              onClick={() => onNavigate("FPGA Implementation")}
              className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-xs font-semibold text-emerald-300"
            >
              <Cpu className="w-4 h-4" /> Proceed to Vivado FPGA Implementation
            </button>
          )}

          {/* Pending Chat Patch Preview */}
          {pendingChatPatch && (
            <div className="rounded-lg bg-purple-500/10 border border-purple-500/35 p-2 text-[11px] space-y-1.5">
              <div className="font-semibold text-purple-200">Agent proposed a code update in chat</div>
              <div className="flex gap-1.5">
                <button
                  onClick={async () => {
                    if (pendingChatPatch.corrected_rtl) setRtlCode(pendingChatPatch.corrected_rtl);
                    if (pendingChatPatch.corrected_tb) setTbCode(pendingChatPatch.corrected_tb);
                    await persistCurrent(
                      pendingChatPatch.corrected_rtl || rtlCode,
                      pendingChatPatch.corrected_tb || tbCode
                    );
                    setPendingChatPatch(null);
                  }}
                  className="px-2 py-1 rounded bg-emerald-500 text-slate-950 font-bold"
                >
                  Apply AI Fix
                </button>
                <button onClick={() => setPendingChatPatch(null)} className="px-2 py-1 rounded bg-[#18243b] text-slate-300">
                  Reject Fix
                </button>
              </div>
            </div>
          )}

          {/* Interactive Single-Agent Chat */}
          <div className="flex-1 flex flex-col border-t border-[#1b273c] pt-2 min-h-[150px]">
            <div className="flex items-center justify-between mb-1.5">
              <span className="text-[11px] font-semibold text-slate-400 flex items-center gap-1">
                <MessageSquare className="w-3.5 h-3.5 text-sky-400" /> Ask Agent About This Design
              </span>
              {chatMessages.length > 0 && (
                <button
                  onClick={() => api.clearAgentChat(project.id).then(() => setChatMessages([]))}
                  className="text-[10px] text-slate-500 hover:text-slate-300"
                >
                  Clear
                </button>
              )}
            </div>
            <div className="flex-1 space-y-1.5 overflow-y-auto max-h-40 pr-1 mb-2">
              {chatMessages.length === 0 && (
                <div className="text-[11px] text-slate-500">
                  Ask anything about your RTL, testbench, timing, width mismatches, or how to fix an error.
                </div>
              )}
              {chatMessages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-lg px-2.5 py-1.5 text-[11px] whitespace-pre-wrap ${
                    m.role === "user"
                      ? "bg-sky-500/15 border border-sky-500/30 text-sky-100 ml-4"
                      : "bg-[#090d16] border border-[#1f2e47] text-slate-200 mr-2"
                  }`}
                >
                  <span className="font-bold text-[10px] uppercase text-slate-400 mr-1.5">
                    {m.role === "user" ? "You" : "Agent"}:
                  </span>
                  {m.content}
                </div>
              ))}
            </div>
            <form onSubmit={handleSendChat} className="flex gap-1.5">
              <input
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="Ask the AI agent..."
                className="flex-1 px-2.5 py-1.5 rounded-lg bg-[#090d16] border border-[#23334d] text-xs text-slate-100 focus:outline-none focus:border-sky-500"
              />
              <button
                type="submit"
                disabled={busy || !chatInput.trim()}
                className="px-2.5 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold disabled:opacity-40"
              >
                <Send className="w-3.5 h-3.5" />
              </button>
            </form>
          </div>
        </div>
      </div>

      {/* BOTTOM PANE: Compiler Terminal, Simulation Output, Test Results & Diff, Waveforms, Tool Log & History */}
      <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] overflow-hidden">
        <div className="px-3 py-2 bg-[#111a2c] border-b border-[#1d2b42] flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                ["compiler", "Compiler Terminal", Terminal],
                ["simulation", "Simulation Output", Activity],
                ["diff", "Test Results & Diff", GitCompare],
                ["waveforms", "Waveforms", Activity],
                ["tools_history", `Tool Log & History (${activeRun?.tool_calls?.length || 0})`, History],
              ] as const
            ).map(([key, label, Icon]) => (
              <button
                key={key}
                onClick={() => setBottomTab(key)}
                className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-medium transition ${
                  bottomTab === key ? "bg-sky-500/20 text-sky-300 border border-sky-500/40" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon className="w-3.5 h-3.5" /> {label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 text-xs">
            <button onClick={handleRevertOriginal} className="flex items-center gap-1 text-slate-400 hover:text-amber-300">
              <RotateCcw className="w-3 h-3" /> Revert to Original
            </button>
          </div>
        </div>

        <div className="p-3">
          {bottomTab === "compiler" && (
            <div className="space-y-2">
              {markers.length > 0 && (
                <div className="space-y-1">
                  {markers.map((m, i) => (
                    <div
                      key={i}
                      className={`px-3 py-1.5 rounded border text-xs font-mono ${
                        m.severity === "error"
                          ? "bg-rose-500/10 border-rose-500/30 text-rose-200"
                          : "bg-amber-500/10 border-amber-500/30 text-amber-200"
                      }`}
                    >
                      [{m.severity.toUpperCase()}] {m.filename}:{m.line} — {m.message}
                    </div>
                  ))}
                </div>
              )}
              <pre className="p-3 rounded-lg bg-[#080c14] border border-[#1a253a] text-xs font-mono text-slate-200 overflow-x-auto max-h-60 whitespace-pre-wrap">
                {compilerLog}
              </pre>
            </div>
          )}

          {bottomTab === "simulation" && (
            <pre className="p-3 rounded-lg bg-[#080c14] border border-[#1a253a] text-xs font-mono text-slate-200 overflow-x-auto max-h-64 whitespace-pre-wrap">
              {simLog || "(Run verification or Auto Debug & Verify to view VVP simulation output.)"}
            </pre>
          )}

          {bottomTab === "diff" && (
            <div className="space-y-3">
              {verdictCard.cases && verdictCard.cases.length > 0 && (
                <div className="space-y-1">
                  {verdictCard.cases.map((c, idx) => (
                    <div
                      key={idx}
                      className={`px-3 py-1.5 rounded border text-xs font-mono ${
                        c.passed ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-200" : "bg-rose-500/10 border-rose-500/30 text-rose-200"
                      }`}
                    >
                      {c.passed ? "[PASS]" : "[FAIL]"} {c.line}
                    </div>
                  ))}
                </div>
              )}
              {activeWorking && activeReport?.has_changes ? (
                <DiffViewer
                  originalCode={activeRun?.original_snapshot?.rtl_code || rtlCode}
                  correctedCode={activeWorking.rtl_code}
                  unifiedDiff={activeReport.unified_diff}
                  changedLines={activeReport.changed_lines}
                  relevantLines={activeReport.relevant_lines}
                />
              ) : pendingChatPatch?.corrected_rtl ? (
                <DiffViewer
                  originalCode={rtlCode}
                  correctedCode={pendingChatPatch.corrected_rtl}
                  unifiedDiff={pendingChatPatch.unified_diff}
                />
              ) : (
                <div className="text-xs text-slate-400">No unapplied AI code diff for the current working copy.</div>
              )}
            </div>
          )}

          {bottomTab === "waveforms" && (
            <div>
              {vcdData && vcdData.available ? (
                <WaveformViewer vcd={vcdData} />
              ) : (
                <div className="text-xs text-slate-400">No VCD waveform captured yet. Run simulation to view waveforms.</div>
              )}
            </div>
          )}

          {bottomTab === "tools_history" && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs">
              <div className="space-y-2">
                <div className="font-semibold text-slate-300 flex items-center gap-1.5">
                  <Wrench className="w-3.5 h-3.5 text-sky-400" /> Agent Tool Execution Log
                </div>
                {(activeRun?.tool_calls || []).length === 0 && (
                  <div className="text-slate-500">No tool calls recorded in the active session yet.</div>
                )}
                {(activeRun?.tool_calls || []).map((t, idx) => (
                  <div key={idx} className="rounded bg-[#090d16] border border-[#1d2b42] p-2">
                    <div className="flex items-center justify-between font-mono text-[11px]">
                      <span className="text-sky-300 font-semibold">{t.tool}</span>
                      <span className={t.success ? "text-emerald-400" : "text-rose-400"}>{t.success ? "OK" : "ERR"}</span>
                    </div>
                    <div className="text-slate-300 mt-0.5">{t.summary}</div>
                  </div>
                ))}
              </div>

              <div className="space-y-2">
                <div className="font-semibold text-slate-300 flex items-center gap-1.5">
                  <History className="w-3.5 h-3.5 text-purple-400" /> Code Backup &amp; Version History
                </div>
                {versions.map((v) => (
                  <div key={v.id} className="flex items-center justify-between rounded bg-[#090d16] border border-[#1d2b42] p-2">
                    <div>
                      <span className="font-mono text-sky-300 font-semibold">v{v.version_num}</span> ·{" "}
                      <span className="text-slate-200">{v.label}</span>
                      <div className="text-[10px] text-slate-500">{v.source}</div>
                    </div>
                    <button
                      onClick={async () => {
                        const r = await api.restoreVersion(project.id, v.id);
                        skipDebounce.current = true;
                        onProjectReplaced(r.project);
                        setRtlCode(r.project.rtl_code);
                        setTbCode(r.project.tb_code);
                        setVersions(r.versions || []);
                      }}
                      className="px-2 py-1 rounded bg-[#18243b] hover:bg-[#223252] text-slate-200 text-[11px]"
                    >
                      Restore
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
