import React, { useEffect, useMemo, useState } from "react";
import {
  Bot,
  CheckCircle2,
  Cpu,
  Download,
  ExternalLink,
  FolderOpen,
  HardDrive,
  Layers,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  Wrench,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import type { BoardInfo, FpgaRunRecord, NavSection, Project, ToolsStatus, VivadoProjectItem } from "../types";

interface FpgaViewProps {
  project: Project;
  boards: BoardInfo[];
  tools: ToolsStatus | null;
  onProjectUpdate: (p: Project) => void;
  onBoardsRefresh?: () => Promise<void> | void;
  onNavigate: (s: NavSection) => void;
}

export const FpgaView: React.FC<FpgaViewProps> = ({
  project,
  boards,
  tools,
  onProjectUpdate,
  onBoardsRefresh,
  onNavigate,
}) => {
  const [vivadoProjectName, setVivadoProjectName] = useState(project.name);
  const [boardKey, setBoardKey] = useState(project.board_key || "unselected");
  const [customPart, setCustomPart] = useState(project.part_name || "");
  const [topModule, setTopModule] = useState(project.top_module || "");
  const [xdcText, setXdcText] = useState(project.xdc_text || "");
  const [xdcValidation, setXdcValidation] = useState<any>(null);
  const [portRows, setPortRows] = useState<any[]>([]);
  const [fpgaResult, setFpgaResult] = useState<FpgaRunRecord | null>(null);
  const [rtlVerified, setRtlVerified] = useState<boolean>(false);
  const [explanations, setExplanations] = useState<string[]>([]);
  const [diagnosis, setDiagnosis] = useState<any>(null);
  const [aiFpgaDiag, setAiFpgaDiag] = useState<any>(null);
  const [vivadoProjects, setVivadoProjects] = useState<VivadoProjectItem[]>([]);
  const [selectedXpr, setSelectedXpr] = useState<string>("");
  const [guiStatus, setGuiStatus] = useState<{ ok?: boolean; message?: string; error?: string } | null>(null);
  const [hwProbe, setHwProbe] = useState<any>(null);
  const [hwConfirm, setHwConfirm] = useState(false);
  const [hwProgMsg, setHwProgMsg] = useState<string>("");
  const [hwProgrammed, setHwProgrammed] = useState<boolean>(false);
  const [hwVerdict, setHwVerdict] = useState<"PENDING" | "PASS" | "FAIL">("PENDING");
  const [busy, setBusy] = useState(false);
  const [autoBuildOnSelect, setAutoBuildOnSelect] = useState(true);
  const [statusNotice, setStatusNotice] = useState<string>("");

  // Vivado Testbench & Behavioral Simulation state
  const [tbFilename, setTbFilename] = useState(project.tb_filename || "testbench.v");
  const [tbCode, setTbCode] = useState(project.tb_code || "");
  const [simTopModule, setSimTopModule] = useState("");
  const [vivadoSimStatus, setVivadoSimStatus] = useState<
    "NOT RUN" | "TESTBENCH GENERATED" | "SIMULATION RUNNING" | "PASS" | "FAIL" | "ERROR"
  >("NOT RUN");
  const [vivadoSimResult, setVivadoSimResult] = useState<{
    total_cases: number;
    passed_count: number;
    failed_count: number;
    attempts_used: number;
    console_log: string;
    xpr_path?: string | null;
    project_structure?: any;
    validation?: any;
  }>({
    total_cases: 0,
    passed_count: 0,
    failed_count: 0,
    attempts_used: 0,
    console_log: "",
  });
  const [simBusy, setSimBusy] = useState(false);
  const simPollRef = React.useRef<number | null>(null);

  // Save Custom Board configuration once
  const [showCustomBoardForm, setShowCustomBoardForm] = useState(false);
  const [cbName, setCbName] = useState("");
  const [cbPart, setCbPart] = useState("");
  const [cbClkPin, setCbClkPin] = useState("");
  const [cbClkMhz, setCbClkMhz] = useState("100");
  const [cbRstPin, setCbRstPin] = useState("");
  const [cbInPins, setCbInPins] = useState("");
  const [cbOutPins, setCbOutPins] = useState("");
  const [cbStd, setCbStd] = useState("LVCMOS33");
  const [cbMsg, setCbMsg] = useState("");

  const refreshXprList = async () => {
    try {
      const res = await api.listVivadoProjects();
      setVivadoProjects(res.projects || []);
      if (!selectedXpr && res.projects?.length) {
        setSelectedXpr(res.projects[0].xpr_path);
      }
    } catch {
      /* agent may be offline */
    }
  };

  useEffect(() => {
    setVivadoProjectName(project.name);
    setBoardKey(project.board_key || "unselected");
    setCustomPart(project.part_name || "");
    setTopModule(project.top_module || "");
    setXdcText(project.xdc_text || "");
    setTbFilename(project.tb_filename || "testbench.v");
    setTbCode(project.tb_code || "");
    const tbMatch = (project.tb_code || "").match(/\bmodule\s+([A-Za-z_][A-Za-z0-9_$]*)/);
    setSimTopModule(tbMatch ? tbMatch[1] : `${project.top_module || "design"}_tb`);
    setAiFpgaDiag(null);
    setHwProgrammed(false);
    setHwVerdict("PENDING");
    refreshXprList();
    api
      .getProject(project.id)
      .then((res) => {
        setRtlVerified(res.latest_simulation?.verification_status === "PASS");
        if (res.fpga_runs?.length) {
          setFpgaResult(res.fpga_runs[0]);
          if (res.fpga_runs[0].project_file_path) setSelectedXpr(res.fpga_runs[0].project_file_path);
        } else {
          setFpgaResult(null);
        }
      })
      .catch(() => {});
  }, [project.id, project.top_module, project.rtl_code]);

  useEffect(() => {
    return () => {
      if (simPollRef.current) window.clearInterval(simPollRef.current);
    };
  }, []);

  const stopSimPolling = () => {
    if (simPollRef.current) {
      window.clearInterval(simPollRef.current);
      simPollRef.current = null;
    }
  };

  const handleSaveTb = async () => {
    setSimBusy(true);
    try {
      const updated = await api.updateProject(project.id, {
        tb_filename: tbFilename.trim() || "testbench.v",
        tb_code: tbCode,
        top_module: topModule,
      });
      onProjectUpdate(updated);
      const val = await api.validateVivadoTb(project.id);
      if (val?.sim_top_module) setSimTopModule(val.sim_top_module);
      setVivadoSimResult((prev) => ({
        ...prev,
        validation: val,
        console_log: val?.valid
          ? `Saved ${updated.tb_filename} cleanly (sim_top=${val.sim_top_module}).`
          : `Saved ${updated.tb_filename}, validation errors:\n- ${(val?.errors || []).join("\n- ")}`,
      }));
    } catch (err: any) {
      setVivadoSimStatus("ERROR");
      setVivadoSimResult((prev) => ({ ...prev, console_log: err.message }));
    } finally {
      setSimBusy(false);
    }
  };

  const pollVivadoAgentJob = (runId: number, onCompleteStatusFallback: "TESTBENCH GENERATED" | "ERROR") => {
    stopSimPolling();
    simPollRef.current = window.setInterval(async () => {
      try {
        const latest = await api.getAgentRun(project.id, runId);
        const vsim = (latest.final_report as any)?.vivado_sim;
        if (vsim) {
          if (vsim.tb_filename) setTbFilename(vsim.tb_filename);
          if (vsim.tb_code) setTbCode(vsim.tb_code);
          if (vsim.sim_top_module) setSimTopModule(vsim.sim_top_module);
          setVivadoSimResult({
            total_cases: vsim.total_cases ?? 0,
            passed_count: vsim.passed_count ?? 0,
            failed_count: vsim.failed_count ?? 0,
            attempts_used: vsim.attempts_used ?? latest.attempts_used ?? 0,
            console_log: vsim.console_log || "",
            xpr_path: vsim.xpr_path || null,
            project_structure: vsim.project_structure || null,
            validation: vsim.validation || null,
          });
          if (
            vsim.status === "TESTBENCH GENERATED" ||
            vsim.status === "SIMULATION RUNNING" ||
            vsim.status === "PASS" ||
            vsim.status === "FAIL" ||
            vsim.status === "ERROR"
          ) {
            setVivadoSimStatus(vsim.status);
          }
        }
        const terminal = new Set(["Verified", "Failed", "Correction Ready", "Needs User Input", "Rejected"]);
        if (terminal.has(latest.status)) {
          stopSimPolling();
          setSimBusy(false);
          if (!vsim?.status) {
            setVivadoSimStatus(latest.status === "Verified" ? "PASS" : onCompleteStatusFallback);
          }
          const refreshed = await api.getProject(project.id);
          onProjectUpdate(refreshed.project);
          setTbFilename(refreshed.project.tb_filename);
          setTbCode(refreshed.project.tb_code);
          await refreshXprList();
        }
      } catch {
        /* keep polling */
      }
    }, 500);
  };

  const handleGenerateVivadoTb = async () => {
    stopSimPolling();
    setSimBusy(true);
    try {
      const res = await api.generateVivadoTb(project.id, { force_regenerate: true, wait: false });
      if (res.status === "ERROR") {
        setVivadoSimStatus("ERROR");
        setVivadoSimResult((prev) => ({ ...prev, console_log: res.error_message || "Testbench generation failed." }));
        setSimBusy(false);
        return;
      }
      if (res.run?.id) {
        pollVivadoAgentJob(res.run.id, "ERROR");
      } else {
        setVivadoSimStatus(res.status || "TESTBENCH GENERATED");
        if (res.tb_code) setTbCode(res.tb_code);
        if (res.tb_filename) setTbFilename(res.tb_filename);
        if (res.sim_top_module) setSimTopModule(res.sim_top_module);
        setSimBusy(false);
      }
    } catch (err: any) {
      setVivadoSimStatus("ERROR");
      setVivadoSimResult((prev) => ({ ...prev, console_log: err.message }));
      setSimBusy(false);
    }
  };

  const handleRunVivadoSimulation = async () => {
    stopSimPolling();
    setSimBusy(true);
    setVivadoSimStatus("SIMULATION RUNNING");
    try {
      await api.updateProject(project.id, {
        tb_filename: tbFilename.trim() || "testbench.v",
        tb_code: tbCode,
        top_module: topModule,
      });
      const res = await api.runVivadoSimulation(project.id, {
        board_key: boardKey,
        part_name: effectivePart || "xc7a35tcpg236-1",
        top_module: topModule,
        sim_top_module: simTopModule,
        project_name: vivadoProjectName.trim() || project.name,
        xdc_text: xdcText,
        max_retries: 5,
        wait: false,
      });
      if (res.run?.id) {
        pollVivadoAgentJob(res.run.id, "ERROR");
      } else {
        setVivadoSimStatus(res.status || "ERROR");
        setSimBusy(false);
      }
    } catch (err: any) {
      setVivadoSimStatus("ERROR");
      setVivadoSimResult((prev) => ({ ...prev, console_log: err.message }));
      setSimBusy(false);
    }
  };

  const selectedBoard = boards.find((b) => b.key === boardKey);
  const effectivePart =
    boardKey === "custom_board" || boardKey === "unknown_board" ? customPart : selectedBoard?.part || "";

  // Parse active XDC pin bindings for the Hardware Verification Guide even when reopened later
  const activePinMap = useMemo(() => {
    if (portRows.length > 0) return portRows;
    const rows: { name: string; pin: string; iostandard: string; label: string }[] = [];
    const re = /PACKAGE_PIN\s+([A-Za-z0-9_]+).*?\[get_ports\s+(?:\{\s*([^}]+)\s*\}|([A-Za-z0-9_$*[\]]+))/gi;
    let m: RegExpExecArray | null;
    while ((m = re.exec(xdcText || "")) !== null) {
      rows.push({ name: (m[2] || m[3] || "").trim(), pin: m[1], iostandard: selectedBoard?.default_iostandard || "LVCMOS33", label: "" });
    }
    return rows;
  }, [portRows, xdcText, selectedBoard]);

  const handleRunVivado = async (runMode: string, xdcOverride?: string, partOverride?: string, topOverride?: string) => {
    setBusy(true);
    setAiFpgaDiag(null);
    const chosenTitle = vivadoProjectName.trim() || project.name;
    setStatusNotice(`Running Vivado (${runMode}) for "${chosenTitle}" (top: '${topOverride ?? topModule}')...`);
    try {
      const res = await api.runFpga(project.id, {
        board_key: boardKey,
        part_name: partOverride ?? effectivePart,
        top_module: topOverride ?? topModule,
        xdc_text: xdcOverride ?? xdcText,
        run_mode: runMode,
        project_name: chosenTitle,
      });
      setFpgaResult(res.fpga_run);
      setExplanations(res.explanations || []);
      setDiagnosis(res.diagnosis || null);
      if (chosenTitle !== project.name) {
        onProjectUpdate({ ...project, name: chosenTitle });
      }
      if (res.fpga_run?.project_file_path) {
        setSelectedXpr(res.fpga_run.project_file_path);
        setStatusNotice(`Vivado .xpr project created: ${res.fpga_run.project_file_path}`);
      } else {
        setStatusNotice("");
      }
      await refreshXprList();
    } catch (err: any) {
      setStatusNotice("");
      setDiagnosis({ summary: err.message, findings: [] });
    } finally {
      setBusy(false);
    }
  };

  const handleBoardChange = async (newKey: string) => {
    setBoardKey(newKey);
    setFpgaResult(null);
    setDiagnosis(null);
    setAiFpgaDiag(null);
    setStatusNotice("");
    if (newKey === "unselected") return;

    const boardObj = boards.find((b) => b.key === newKey);
    const partForBoard = newKey === "custom_board" || newKey === "unknown_board" ? customPart : boardObj?.part || "";
    setCustomPart(partForBoard);

    if (newKey !== "custom_board" && newKey !== "unknown_board") {
      try {
        const res = await api.autoXdc(project.id, { board_key: newKey, top_module: topModule });
        setXdcText(res.xdc_text);
        setPortRows(res.ports || []);
        setXdcValidation(res.validation);
        setTopModule(res.top_module);
        onProjectUpdate({ ...project, board_key: newKey, part_name: res.part_name, top_module: res.top_module, xdc_text: res.xdc_text });
        if (autoBuildOnSelect && tools?.vivado?.available) {
          if (res.validation?.is_valid) {
            await handleRunVivado("full_bitstream", res.xdc_text, res.part_name, res.top_module);
          } else {
            await handleRunVivado("project_only", res.xdc_text, res.part_name, res.top_module);
            setStatusNotice(
              "Vivado .xpr project created! Some ports could not be auto-mapped safely because board pins are exhausted/unknown — review pins below before generating Bitstream."
            );
          }
        }
      } catch (err: any) {
        setDiagnosis({ summary: err.message, findings: [] });
      }
    }
  };

  const handleSaveCustomBoard = async (e: React.FormEvent) => {
    e.preventDefault();
    setCbMsg("");
    try {
      const res = await api.saveCustomBoard({
        name: cbName.trim(),
        part: cbPart.trim(),
        default_clock_pin: cbClkPin.trim(),
        default_clock_mhz: Number(cbClkMhz) || 100,
        default_iostandard: cbStd.trim() || "LVCMOS33",
        reset_pin: cbRstPin.trim(),
        input_pins: cbInPins.split(/[\s,;]+/).filter(Boolean),
        output_pins: cbOutPins.split(/[\s,;]+/).filter(Boolean),
      });
      await onBoardsRefresh?.();
      setCbMsg(`Saved board "${res.board.name}" (${res.board.part}). Selecting it now...`);
      setShowCustomBoardForm(false);
      await handleBoardChange(res.board.board_key);
    } catch (err: any) {
      setCbMsg(err.message);
    }
  };

  const handleAiDiagnoseVivado = async () => {
    if (!fpgaResult) return;
    setBusy(true);
    try {
      const res = await api.aiDiagnoseFpga(project.id, fpgaResult.id);
      setAiFpgaDiag(res);
    } catch (err: any) {
      setAiFpgaDiag({ status: "FAILED", error_message: err.message });
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchGui = async (action: string) => {
    setGuiStatus(null);
    try {
      const res = await api.launchVivadoGui(action, selectedXpr || undefined);
      setGuiStatus({ ok: Boolean(res.launched), message: res.message, error: res.error });
    } catch (err: any) {
      setGuiStatus({ ok: false, error: err.message });
    }
  };

  const vivadoAvailable = Boolean(tools?.vivado?.available);

  // Build exact 13-stage dashboard model from real statuses
  const stageStatusByKey = useMemo(() => {
    const map: Record<string, string> = {};
    (fpgaResult?.stages || []).forEach((s) => {
      map[s.key] = s.status;
    });
    return [
      { label: "RTL VERIFIED", status: rtlVerified ? "PASS" : "PENDING" },
      { label: "BOARD SELECTED", status: boardKey !== "unselected" && Boolean(effectivePart) ? "PASS" : "PENDING" },
      { label: "FPGA PROJECT CREATED", status: map.PROJECT_CREATION || "PENDING" },
      { label: "XDC GENERATED", status: xdcText.trim() && xdcValidation?.is_valid !== false ? "PASS" : xdcText.trim() ? "WARN" : "PENDING" },
      { label: "RTL ELABORATION", status: map.RTL_ELABORATION || "PENDING" },
      { label: "SYNTHESIS", status: map.SYNTHESIS || "PENDING" },
      { label: "OPTIMIZATION", status: map.OPTIMIZATION || "PENDING" },
      { label: "PLACEMENT", status: map.PLACEMENT || "PENDING" },
      { label: "ROUTING", status: map.ROUTING || "PENDING" },
      { label: "TIMING ANALYSIS", status: map.TIMING_ANALYSIS || "PENDING" },
      { label: "BITSTREAM GENERATION", status: fpgaResult?.bitstream_exists ? "PASS" : map.BITSTREAM || "PENDING" },
      { label: "HARDWARE PROGRAMMING", status: hwProgrammed ? "PASS" : "PENDING" },
      { label: "HARDWARE VERIFICATION", status: hwVerdict },
    ];
  }, [rtlVerified, boardKey, effectivePart, fpgaResult, xdcText, xdcValidation, hwProgrammed, hwVerdict]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-100">FPGA Implementation &amp; Real Vivado Control Center</h1>
          <p className="text-xs text-slate-400">
            Select your FPGA board once — XDC pin mapping, Vivado project creation, synthesis, implementation, bitstream generation, and GUI launch run automatically.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          {vivadoAvailable ? (
            <span className="px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 font-medium">
              Vivado Ready · {tools?.vivado?.version}
            </span>
          ) : (
            <button
              onClick={() => onNavigate("Settings")}
              className="px-3 py-1 rounded-full bg-rose-500/15 border border-rose-500/40 text-rose-300 font-medium"
            >
              Vivado Not Detected — Configure Path
            </button>
          )}
        </div>
      </div>

      {/* 13-STAGE RTL-TO-FPGA PIPELINE TRACKER */}
      <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-2.5">
        <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
          Complete 13-Stage RTL-to-FPGA Automation Status
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
          {stageStatusByKey.map((st, idx) => (
            <div
              key={idx}
              className={`p-2 rounded-lg border text-[10px] ${
                st.status === "PASS"
                  ? "bg-emerald-500/10 border-emerald-500/40 text-emerald-300"
                  : st.status === "FAIL"
                    ? "bg-rose-500/10 border-rose-500/40 text-rose-300"
                    : st.status === "WARN"
                      ? "bg-amber-500/10 border-amber-500/40 text-amber-300"
                      : "bg-[#090d16] border-[#1f2e47] text-slate-400"
              }`}
            >
              <div className="font-bold truncate">{st.label}</div>
              <div className="font-mono mt-0.5">{st.status}</div>
            </div>
          ))}
        </div>
      </div>

      {/* REAL ACTUAL VIVADO GUI LAUNCHER */}
      <div className="rounded-xl bg-gradient-to-br from-[#101a2e] to-[#0c1322] border border-sky-500/35 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-bold text-sky-300 flex items-center gap-2">
              <ExternalLink className="w-4 h-4" /> Real Xilinx Vivado Desktop GUI Launcher (via Local Agent)
            </h2>
            <p className="text-xs text-slate-400">
              Opens your real generated <code>.xpr</code> project, checkpoints, device view, and reports directly in desktop Vivado.
            </p>
          </div>
          <button
            onClick={() => handleLaunchGui("open_vivado")}
            disabled={!tools?.agent_connected}
            className="px-4 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-slate-950 font-bold text-xs shadow-lg shadow-sky-500/20"
          >
            OPEN ACTUAL VIVADO
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="md:col-span-2 flex gap-2">
            <select
              value={selectedXpr}
              onChange={(e) => setSelectedXpr(e.target.value)}
              className="flex-1 px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-xs font-mono text-slate-200"
            >
              <option value="">
                {vivadoProjects.length ? "-- Select a generated .xpr project --" : "No .xpr projects found yet"}
              </option>
              {vivadoProjects.map((xp) => (
                <option key={xp.xpr_path} value={xp.xpr_path}>
                  {xp.name} ({xp.xpr_path})
                </option>
              ))}
            </select>
            <button onClick={refreshXprList} className="px-2.5 py-2 rounded-lg bg-[#162136] border border-[#283a59] text-slate-300">
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
          <div className="rounded-lg bg-[#090e18] border border-[#1d2b42] px-3 py-2 text-[11px] font-mono text-slate-300 truncate">
            {tools?.vivado?.vivado_path || "Vivado not detected"}
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {[
            { action: "open_project", label: "Open Vivado Project" },
            { action: "open_synth", label: "Open Synthesized Design" },
            { action: "open_impl", label: "Open Implemented Design" },
            { action: "open_device", label: "Open Device View" },
            { action: "open_hw_manager", label: "Open Hardware Manager" },
            { action: "open_project_folder", label: "Open Project Folder" },
            { action: "open_reports_folder", label: "Open Reports Folder" },
          ].map((btn) => (
            <button
              key={btn.action}
              onClick={() => handleLaunchGui(btn.action)}
              disabled={!tools?.agent_connected}
              className="px-2.5 py-1.5 rounded-lg bg-[#141f33] hover:bg-[#1c2b46] disabled:opacity-45 border border-[#253754] text-xs text-slate-200 flex items-center gap-1.5"
            >
              {btn.action.includes("folder") ? <FolderOpen className="w-3.5 h-3.5 text-amber-400" /> : <Layers className="w-3.5 h-3.5 text-sky-400" />}
              {btn.label}
            </button>
          ))}
        </div>

        {guiStatus && (
          <div
            className={`rounded-lg p-2.5 text-xs border ${
              guiStatus.ok ? "bg-emerald-950/30 border-emerald-500/40 text-emerald-200" : "bg-rose-950/30 border-rose-500/40 text-rose-200"
            }`}
          >
            {guiStatus.ok ? guiStatus.message : guiStatus.error}
          </div>
        )}
      </div>

      {/* Board Selection + Custom Saved Board Wizard + XDC */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-3.5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
              <Cpu className="w-4 h-4 text-sky-400" /> Select FPGA Board
            </h2>
            <button
              onClick={() => setShowCustomBoardForm((v) => !v)}
              className="flex items-center gap-1 px-2.5 py-1 rounded bg-[#162136] hover:bg-[#1f2e4b] border border-[#2a3f63] text-[11px] text-sky-300"
            >
              <Plus className="w-3 h-3" /> Save Custom Board
            </button>
          </div>

          {showCustomBoardForm && (
            <form onSubmit={handleSaveCustomBoard} className="rounded-lg bg-[#090d16] border border-[#23334d] p-3 space-y-2 text-xs">
              <div className="font-semibold text-sky-300">Save Official Board Configuration Once</div>
              <input
                required
                value={cbName}
                onChange={(e) => setCbName(e.target.value)}
                placeholder="Board Name (e.g., Digilent Cmod A7-35T)"
                className="w-full px-2.5 py-1.5 rounded bg-[#0e1523] border border-[#23334d] text-slate-100"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  required
                  value={cbPart}
                  onChange={(e) => setCbPart(e.target.value)}
                  placeholder="FPGA Part (e.g., xc7a35tcpg236-1)"
                  className="px-2.5 py-1.5 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
                />
                <input
                  value={cbStd}
                  onChange={(e) => setCbStd(e.target.value)}
                  placeholder="IOSTANDARD (LVCMOS33)"
                  className="px-2.5 py-1.5 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
                />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <input
                  value={cbClkPin}
                  onChange={(e) => setCbClkPin(e.target.value)}
                  placeholder="Clock Pin (e.g. W5)"
                  className="px-2 py-1.5 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
                />
                <input
                  value={cbClkMhz}
                  onChange={(e) => setCbClkMhz(e.target.value)}
                  placeholder="MHz (100)"
                  className="px-2 py-1.5 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
                />
                <input
                  value={cbRstPin}
                  onChange={(e) => setCbRstPin(e.target.value)}
                  placeholder="Reset Pin (optional)"
                  className="px-2 py-1.5 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
                />
              </div>
              <input
                value={cbInPins}
                onChange={(e) => setCbInPins(e.target.value)}
                placeholder="Verified Switch/Input Pins (comma separated: V17, V16, W16, W17)"
                className="w-full px-2.5 py-1.5 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
              />
              <input
                value={cbOutPins}
                onChange={(e) => setCbOutPins(e.target.value)}
                placeholder="Verified LED/Output Pins (comma separated: U16, E19, U19, V19)"
                className="w-full px-2.5 py-1.5 rounded bg-[#0e1523] border border-[#23334d] font-mono text-slate-100"
              />
              <button type="submit" className="px-3 py-1.5 rounded bg-sky-500 text-slate-950 font-bold">
                Save Board Permanently
              </button>
              {cbMsg && <div className="text-emerald-300">{cbMsg}</div>}
            </form>
          )}

          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input type="checkbox" checked={autoBuildOnSelect} onChange={(e) => setAutoBuildOnSelect(e.target.checked)} />
            Auto-create Vivado project, XDC, synthesis, impl &amp; bitstream on board selection
          </label>

          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Vivado Project Title (.xpr name)</label>
            <input
              value={vivadoProjectName}
              onChange={(e) => setVivadoProjectName(e.target.value)}
              placeholder="Project Name"
              className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-xs font-semibold text-slate-100"
            />
          </div>

          <div>
            <label className="block text-[11px] text-slate-400 mb-1">FPGA Board</label>
            <select
              value={boardKey}
              onChange={(e) => handleBoardChange(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-xs text-slate-100"
            >
              {boards.map((b) => (
                <option key={b.key} value={b.key}>
                  {b.name} {b.part ? `(${b.part})` : ""}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">FPGA Part</label>
              <input
                value={effectivePart}
                onChange={(e) => setCustomPart(e.target.value)}
                readOnly={boardKey !== "custom_board" && boardKey !== "unknown_board"}
                placeholder="xc7z020clg484-1"
                className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-xs font-mono text-slate-200"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Top Module</label>
              <input
                value={topModule}
                onChange={(e) => setTopModule(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-xs font-mono text-slate-200"
              />
            </div>
          </div>

          {portRows.length > 0 && (
            <div className="rounded-lg bg-[#090e18] border border-[#1c2940] p-2.5 max-h-48 overflow-auto space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] text-slate-400 font-semibold">Board Pin Assignments (Editable)</span>
                <button
                  type="button"
                  onClick={async () => {
                    const map: Record<string, string> = {};
                    portRows.forEach((p) => {
                      if (p.pin && p.pin.trim()) map[p.name] = p.pin.trim();
                    });
                    const res = await api.autoXdc(project.id, {
                      board_key: boardKey,
                      top_module: topModule,
                      pin_assignments: map,
                    });
                    setXdcText(res.xdc_text);
                    setPortRows(res.ports || []);
                    setXdcValidation(res.validation);
                  }}
                  className="px-2 py-0.5 rounded bg-sky-500/20 border border-sky-500/40 text-sky-300 text-[10px] font-semibold"
                >
                  Apply Pins to XDC
                </button>
              </div>
              <div className="space-y-1 text-[11px] font-mono">
                {portRows.map((p, idx) => (
                  <div key={idx} className="flex items-center justify-between gap-2">
                    <span className="text-slate-300 truncate">{p.name} ({p.direction})</span>
                    <div className="flex items-center gap-1 shrink-0">
                      <input
                        value={p.pin || ""}
                        onChange={(e) => {
                          const val = e.target.value.toUpperCase();
                          setPortRows((prev) => prev.map((row, rIdx) => (rIdx === idx ? { ...row, pin: val } : row)));
                        }}
                        placeholder="PIN"
                        className={`w-16 px-1.5 py-0.5 rounded bg-[#0e1523] border text-center ${
                          p.pin ? "border-[#253754] text-sky-300" : "border-amber-500/60 text-amber-300"
                        }`}
                      />
                      <span className="text-slate-500 text-[10px]">{p.iostandard}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {statusNotice && <div className="rounded-lg bg-sky-950/35 border border-sky-500/40 p-2.5 text-xs text-sky-200">{statusNotice}</div>}

          <div className="flex flex-wrap gap-2 pt-1">
            <button
              onClick={() => handleRunVivado("project_only")}
              disabled={busy || !vivadoAvailable || !effectivePart}
              className="px-3 py-1.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 disabled:opacity-45 border border-sky-500/40 text-xs font-medium text-sky-300"
            >
              Create .xpr Project
            </button>
            <button
              onClick={() => handleRunVivado("synth_only")}
              disabled={busy || !vivadoAvailable || !effectivePart}
              className="px-3 py-1.5 rounded-lg bg-[#162136] border border-[#283a59] text-xs text-slate-200 disabled:opacity-45"
            >
              Synthesize
            </button>
            <button
              onClick={() => handleRunVivado("impl_only")}
              disabled={busy || !vivadoAvailable || !effectivePart}
              className="px-3 py-1.5 rounded-lg bg-[#162136] border border-[#283a59] text-xs text-slate-200 disabled:opacity-45"
            >
              Implement + Timing
            </button>
            <button
              onClick={() => handleRunVivado("full_bitstream")}
              disabled={busy || !vivadoAvailable || !effectivePart}
              className="px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-45 text-slate-950 font-bold text-xs flex items-center gap-1.5"
            >
              <Play className="w-3.5 h-3.5" /> {busy ? "Running Vivado..." : "Generate Bitstream (.bit)"}
            </button>
          </div>
        </div>

        {/* XDC Editor */}
        <div className="lg:col-span-7 rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-200">Vivado Constraints (.xdc)</h2>
            <button
              onClick={() => handleBoardChange(boardKey)}
              disabled={boardKey === "unselected"}
              className="px-2.5 py-1 rounded bg-sky-500/15 border border-sky-500/35 text-sky-300 text-xs"
            >
              Regenerate XDC
            </button>
          </div>
          <textarea
            value={xdcText}
            onChange={(e) => setXdcText(e.target.value)}
            rows={11}
            spellCheck={false}
            className="w-full p-3 rounded-lg bg-[#080c14] border border-[#1f2c42] font-mono text-xs text-slate-200 focus:border-sky-400 focus:outline-none"
          />
          {xdcValidation && (
            <div className={`text-xs ${xdcValidation.is_valid ? "text-emerald-400" : "text-amber-300"}`}>
              {(xdcValidation.messages || []).join(" ")}
            </div>
          )}
        </div>
      </div>

      {/* VIVADO BEHAVIORAL TESTBENCH & SIMULATION SECTION */}
      <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Bot className="w-4 h-4 text-purple-400" />
            <h2 className="text-sm font-semibold text-slate-100">Vivado Behavioral Testbench &amp; Simulation</h2>
            <span
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${
                vivadoSimStatus === "PASS"
                  ? "bg-emerald-500/20 text-emerald-300 border-emerald-500/40"
                  : vivadoSimStatus === "FAIL" || vivadoSimStatus === "ERROR"
                  ? "bg-rose-500/20 text-rose-300 border-rose-500/40"
                  : vivadoSimStatus === "SIMULATION RUNNING"
                  ? "bg-amber-500/20 text-amber-300 border-amber-500/40 animate-pulse"
                  : vivadoSimStatus === "TESTBENCH GENERATED"
                  ? "bg-sky-500/20 text-sky-300 border-sky-500/40"
                  : "bg-slate-800 text-slate-300 border-slate-700"
              }`}
            >
              {vivadoSimStatus}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <button
              onClick={handleSaveTb}
              disabled={simBusy}
              className="px-3 py-1.5 rounded-lg bg-[#162136] hover:bg-[#1e2d48] border border-[#283a59] text-slate-200 font-semibold"
            >
              Edit &amp; Save TB
            </button>
            <button
              onClick={handleGenerateVivadoTb}
              disabled={simBusy}
              className="px-3 py-1.5 rounded-lg bg-purple-500/20 hover:bg-purple-500/30 border border-purple-500/40 text-purple-200 font-semibold"
            >
              {simBusy && vivadoSimStatus !== "SIMULATION RUNNING" ? "Generating TB..." : "Regenerate Testbench"}
            </button>
            <button
              onClick={handleRunVivadoSimulation}
              disabled={simBusy || !vivadoAvailable}
              className="px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-45 text-slate-950 font-bold flex items-center gap-1.5"
            >
              <Play className="w-3.5 h-3.5" /> {vivadoSimStatus === "SIMULATION RUNNING" ? "Running xsim..." : "Run Simulation"}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-5 gap-3 text-xs">
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Testbench Filename (<code>sim/</code>)</label>
            <input
              value={tbFilename}
              onChange={(e) => setTbFilename(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#090e18] border border-[#23334d] font-mono text-slate-200"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Simulation Top Module (<code>sim_1</code>)</label>
            <input
              value={simTopModule}
              onChange={(e) => setSimTopModule(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-[#090e18] border border-[#23334d] font-mono text-sky-300"
            />
          </div>
          <div className="p-2.5 rounded-lg bg-[#090e18] border border-[#1d2b42]">
            <div className="text-[11px] text-slate-400">Cases Generated</div>
            <div className="text-base font-bold font-mono text-slate-100">{vivadoSimResult.total_cases}</div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#090e18] border border-[#1d2b42]">
            <div className="text-[11px] text-slate-400">Cases Passed</div>
            <div className="text-base font-bold font-mono text-emerald-400">{vivadoSimResult.passed_count}</div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#090e18] border border-[#1d2b42]">
            <div className="text-[11px] text-slate-400">Cases Failed / Retries</div>
            <div className="text-base font-bold font-mono text-rose-400">
              {vivadoSimResult.failed_count} <span className="text-[11px] text-slate-400 font-normal">({vivadoSimResult.attempts_used} fix tries)</span>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold text-slate-300">
              Testbench Editor (<code>{tbFilename}</code> &mdash; added strictly to Vivado <code>sim_1</code>)
            </div>
            <textarea
              value={tbCode}
              onChange={(e) => setTbCode(e.target.value)}
              rows={11}
              spellCheck={false}
              className="w-full p-3 rounded-lg bg-[#080c14] border border-[#1f2c42] font-mono text-xs text-slate-200 focus:border-purple-400 focus:outline-none"
            />
          </div>
          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold text-slate-300">
              Actual Vivado Behavioral Console Logs (<code>xvlog</code> / <code>elaborate</code> / <code>xsim</code>)
            </div>
            <pre className="h-[222px] overflow-auto p-3 rounded-lg bg-[#080c14] border border-[#1f2c42] font-mono text-[11px] text-slate-300 whitespace-pre-wrap">
              {vivadoSimResult.console_log ||
                "Click `Regenerate Testbench` or `Run Simulation` to create separated Vivado `src/`, `sim/`, `constraints/`, `project/*.xpr` folders and run real behavioral xsim."}
            </pre>
            {vivadoSimResult.project_structure && (
              <div className="text-[11px] font-mono text-sky-300 truncate">
                Structure: src/[{(vivadoSimResult.project_structure.rtl_files || []).join(", ")}] | sim/[
                {(vivadoSimResult.project_structure.sim_files || []).join(", ")}] | project/{vivadoSimResult.project_structure.xpr_file?.split(/[\\/]/).pop()}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Vivado Results, Reports & AI Agent Error Resolution */}
      {fpgaResult && (
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100">
              Vivado Implementation Report ({fpgaResult.duration_sec.toFixed(1)}s · Stage: {fpgaResult.stage_reached})
            </h2>
            <div className="flex flex-wrap gap-2">
              {(!fpgaResult.success || (fpgaResult.timing?.wns_ns != null && fpgaResult.timing.wns_ns < 0)) && (
                <button
                  onClick={handleAiDiagnoseVivado}
                  disabled={busy}
                  className="px-3.5 py-1.5 rounded-lg bg-purple-500/20 hover:bg-purple-500/30 border border-purple-500/40 text-purple-200 font-semibold text-xs flex items-center gap-1.5"
                >
                  <Bot className="w-3.5 h-3.5" /> Diagnose Vivado Error with AI Agent
                </button>
              )}
              {fpgaResult.bitstream_exists && fpgaResult.bitstream_path && (
                <a
                  href={`/api/vivado/bitstream/download?path=${encodeURIComponent(fpgaResult.bitstream_path)}`}
                  className="px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-xs flex items-center gap-1.5"
                >
                  <Download className="w-3.5 h-3.5" /> Download Bitstream (.bit)
                </a>
              )}
            </div>
          </div>

          {fpgaResult.utilization && (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-lg bg-[#090e18] border border-[#1d2b42]">
                <div className="text-slate-400">Slice LUTs</div>
                <div className="text-base font-bold font-mono text-slate-100">
                  {fpgaResult.utilization.lut_used} / {fpgaResult.utilization.lut_avail}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-[#090e18] border border-[#1d2b42]">
                <div className="text-slate-400">Flip-Flops</div>
                <div className="text-base font-bold font-mono text-slate-100">
                  {fpgaResult.utilization.ff_used} / {fpgaResult.utilization.ff_avail}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-[#090e18] border border-[#1d2b42]">
                <div className="text-slate-400">WNS Timing Slack</div>
                <div className={`text-base font-bold font-mono ${fpgaResult.timing?.wns_ns != null && fpgaResult.timing.wns_ns < 0 ? "text-rose-300" : "text-sky-300"}`}>
                  {fpgaResult.timing?.wns_ns != null ? `${fpgaResult.timing.wns_ns.toFixed(3)} ns` : "Combinational / N/A"}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-[#090e18] border border-[#1d2b42]">
                <div className="text-slate-400">On-Chip Power</div>
                <div className="text-base font-bold font-mono text-emerald-300">
                  {fpgaResult.power?.available && fpgaResult.power.total_on_chip_w != null
                    ? `${fpgaResult.power.total_on_chip_w.toFixed(3)} W`
                    : "N/A"}
                </div>
              </div>
            </div>
          )}

          {aiFpgaDiag && (
            <div className="rounded-xl bg-purple-950/20 border border-purple-500/40 p-4 space-y-2 text-xs">
              <div className="font-bold text-purple-200 flex items-center gap-1.5">
                <Wrench className="w-4 h-4" /> Single AI Agent Vivado Diagnosis ({aiFpgaDiag.issue_category || aiFpgaDiag.status})
              </div>
              {aiFpgaDiag.error_message && <div className="text-rose-300">{aiFpgaDiag.error_message}</div>}
              {aiFpgaDiag.root_cause && <div className="text-slate-100"><strong>Root Cause:</strong> {aiFpgaDiag.root_cause}</div>}
              {aiFpgaDiag.explanation && <div className="text-slate-300">{aiFpgaDiag.explanation}</div>}
              {(aiFpgaDiag.proposed_rtl || aiFpgaDiag.proposed_xdc) && (
                <button
                  onClick={async () => {
                    const updated = await api.updateProject(project.id, {
                      ...(aiFpgaDiag.proposed_rtl ? { rtl_code: aiFpgaDiag.proposed_rtl } : {}),
                      ...(aiFpgaDiag.proposed_xdc ? { xdc_text: aiFpgaDiag.proposed_xdc } : {}),
                    });
                    onProjectUpdate(updated);
                    if (aiFpgaDiag.proposed_xdc) setXdcText(aiFpgaDiag.proposed_xdc);
                    if (aiFpgaDiag.proposed_rtl) {
                      await api.startAgentRun(project.id, {
                        mode: "interactive",
                        max_retries: 2,
                        user_guidance: "Verify Vivado RTL fix cleanly via static analysis and simulation.",
                        auto_apply_verified: true,
                        wait: true,
                      });
                      const refreshed = await api.getProject(project.id);
                      onProjectUpdate(refreshed.project);
                    }
                    await handleRunVivado("full_bitstream", aiFpgaDiag.proposed_xdc || xdcText);
                  }}
                  className="px-3 py-1.5 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold"
                >
                  Auto-Fix RTL &rarr; Re-Verify &rarr; Re-run Vivado
                </button>
              )}
            </div>
          )}

          {explanations.length > 0 && (
            <div className="text-xs text-slate-300 space-y-1 bg-[#0a101b] p-3 rounded-lg border border-[#1a263b]">
              {explanations.map((ex, i) => (
                <div key={i}>• {ex.replace(/\*\*/g, "")}</div>
              ))}
            </div>
          )}
        </div>
      )}

      {diagnosis && diagnosis.findings?.length > 0 && (
        <div className="rounded-xl bg-rose-950/25 border border-rose-500/40 p-4 space-y-2 text-xs">
          <div className="font-bold text-rose-300">{diagnosis.summary}</div>
          {diagnosis.findings.map((f: any, idx: number) => (
            <div key={idx} className="p-2.5 rounded bg-black/30 border border-rose-900/40">
              <div className="font-semibold text-slate-100">{f.title}</div>
              <div className="text-slate-300 mt-0.5">{f.beginner_explanation}</div>
              <div className="text-sky-300 mt-0.5">Fix: {f.how_to_fix}</div>
            </div>
          ))}
        </div>
      )}

      {/* HARDWARE PROGRAMMING & HARDWARE VERIFICATION GUIDE */}
      <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-5 space-y-4">
        <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
          <HardDrive className="w-4 h-4 text-purple-400" /> Hardware Programming &amp; Guided Board Verification
        </h2>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <button
            onClick={async () => {
              try {
                setHwProbe(await api.detectHwTargets());
              } catch (err: any) {
                setHwProbe({ message: err.message });
              }
            }}
            disabled={!vivadoAvailable}
            className="px-3.5 py-1.5 rounded-lg bg-[#162136] border border-[#283a59] text-slate-200"
          >
            Detect FPGA Device (USB-JTAG)
          </button>
          <button
            onClick={() => handleLaunchGui("open_hw_manager")}
            disabled={!tools?.agent_connected}
            className="px-3.5 py-1.5 rounded-lg bg-[#162136] border border-[#283a59] text-sky-300"
          >
            Open Vivado Hardware Manager
          </button>
          {hwProbe && <span className="text-slate-300">{hwProbe.message}</span>}
        </div>

        {fpgaResult?.bitstream_exists && fpgaResult.bitstream_path && (
          <div className="pt-3 border-t border-[#1d2b42] space-y-2 text-xs">
            <label className="flex items-center gap-2 text-amber-200 cursor-pointer">
              <input type="checkbox" checked={hwConfirm} onChange={(e) => setHwConfirm(e.target.checked)} />
              <ShieldAlert className="w-4 h-4 text-amber-400" />
              I confirm the physical FPGA board is connected and authorize programming <code>{fpgaResult.bitstream_path}</code>.
            </label>
            <button
              onClick={async () => {
                try {
                  const r = await api.programFpga(fpgaResult.bitstream_path!, hwConfirm);
                  setHwProgMsg(r.message);
                  if (r.success) setHwProgrammed(true);
                } catch (err: any) {
                  setHwProgMsg(err.message);
                }
              }}
              disabled={!hwConfirm || !vivadoAvailable}
              className="px-4 py-1.5 rounded-lg bg-purple-500 hover:bg-purple-400 disabled:opacity-45 text-slate-950 font-semibold"
            >
              Program Physical FPGA Now
            </button>
            {hwProgMsg && <div className="text-sky-300">{hwProgMsg}</div>}
          </div>
        )}

        {/* Hardware Pin-to-Test Verification Matrix */}
        {activePinMap.length > 0 && (
          <div className="pt-3 border-t border-[#1d2b42] space-y-2 text-xs">
            <div className="font-semibold text-slate-200">Physical Board Test Guide (Mapped Pins &amp; Expected Behavior)</div>
            {project.expected_output && (
              <div className="p-2 rounded bg-[#090d16] border border-[#1f2e47] font-mono text-[11px] text-emerald-300">
                Expected Output: {project.expected_output}
              </div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 font-mono text-[11px]">
              {activePinMap.map((p, idx) => (
                <div key={idx} className="p-2 rounded bg-[#090d16] border border-[#1f2e47] flex justify-between">
                  <span className="text-slate-300">{p.name}</span>
                  <span className="text-sky-300">Pin {p.pin} ({p.label || p.iostandard})</span>
                </div>
              ))}
            </div>
            <div className="flex items-center gap-2 pt-1">
              <span className="text-slate-400">Observed Hardware Behavior:</span>
              <button
                onClick={() => setHwVerdict("PASS")}
                className={`px-3 py-1 rounded font-semibold flex items-center gap-1 ${
                  hwVerdict === "PASS" ? "bg-emerald-500 text-slate-950" : "bg-[#162136] text-emerald-300"
                }`}
              >
                <CheckCircle2 className="w-3.5 h-3.5" /> Hardware PASS
              </button>
              <button
                onClick={() => setHwVerdict("FAIL")}
                className={`px-3 py-1 rounded font-semibold flex items-center gap-1 ${
                  hwVerdict === "FAIL" ? "bg-rose-500 text-slate-950" : "bg-[#162136] text-rose-300"
                }`}
              >
                <XCircle className="w-3.5 h-3.5" /> Hardware FAIL
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
