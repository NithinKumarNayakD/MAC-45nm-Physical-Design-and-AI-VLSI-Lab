import React from "react";
import { Activity, AlertTriangle, CheckCircle2, Cpu, FolderPlus, Terminal } from "lucide-react";
import type { NavSection, Project, ToolsStatus } from "../types";

interface DashboardViewProps {
  dashboard: any;
  tools: ToolsStatus | null;
  samples: any[];
  onNavigate: (s: NavSection) => void;
  onSelectProject: (p: Project) => void;
  onQuickStartSample: (sampleKey: string) => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({
  dashboard,
  tools,
  samples,
  onNavigate,
  onSelectProject,
  onQuickStartSample,
}) => {
  const latestFpga = dashboard?.recent_fpga_runs?.[0];
  const latestSim = dashboard?.recent_simulations?.[0];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-100">AI VLSI LAB — Engineering Workspace</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Unified RTL Verification, AI Debugging, Icarus Verilog Simulation &amp; Real Xilinx Vivado FPGA Suite
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => onNavigate("RTL Editor")}
            className="px-3.5 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-xs transition"
          >
            Open RTL Editor
          </button>
          <button
            onClick={() => onNavigate("FPGA Implementation")}
            className="px-3.5 py-2 rounded-lg bg-[#162136] hover:bg-[#1e2d48] border border-[#283a59] text-slate-200 font-medium text-xs transition"
          >
            FPGA &amp; Vivado Center
          </button>
        </div>
      </div>

      {/* Top Metrics Row */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4">
          <div className="text-[11px] text-slate-400 uppercase tracking-wider">SQLite &amp; AI Status</div>
          <div className="text-2xl font-bold text-slate-100 mt-1">{dashboard?.project_count ?? 0}</div>
          <div className="text-xs mt-1 flex items-center justify-between">
            <span className="text-sky-400">Persisted RTL projects</span>
            <span className={dashboard?.ai_status?.connected ? "text-emerald-400 font-medium" : "text-slate-400"}>
              AI Agent: {dashboard?.ai_status?.connected ? "Connected" : "Disconnected"}
            </span>
          </div>
        </div>

        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4">
          <div className="text-[11px] text-slate-400 uppercase tracking-wider">EDA Toolchain</div>
          <div className="mt-1.5 space-y-1 text-xs">
            <div className="flex justify-between">
              <span className="text-slate-400">Icarus Verilog:</span>
              <span className={tools?.iverilog?.available ? "text-emerald-400 font-medium" : "text-rose-400"}>
                {tools?.iverilog?.available ? "Ready" : "Unavailable"}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Xilinx Vivado:</span>
              <span className={tools?.vivado?.available ? "text-emerald-400 font-medium" : "text-amber-400"}>
                {tools?.vivado?.available ? tools.vivado.version?.split(" ")[1] || "Detected" : "Not Detected"}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Cadence ASIC:</span>
              <span className={tools?.cadence?.available ? "text-emerald-400" : "text-slate-500"}>
                {tools?.cadence?.available ? "Ready" : "Not Installed"}
              </span>
            </div>
          </div>
        </div>

        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4">
          <div className="text-[11px] text-slate-400 uppercase tracking-wider">Latest Simulation</div>
          {latestSim ? (
            <>
              <div className="flex items-center gap-2 mt-1">
                <span
                  className={`text-lg font-bold ${
                    latestSim.verification_status === "PASS" ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {latestSim.verification_status}
                </span>
              </div>
              <div className="text-xs text-slate-400 mt-1 truncate">
                {latestSim.project_name} ({latestSim.passed_count} passed / {latestSim.failed_count} failed)
              </div>
            </>
          ) : (
            <div className="text-xs text-slate-500 mt-2">No simulation runs recorded yet.</div>
          )}
        </div>

        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4">
          <div className="text-[11px] text-slate-400 uppercase tracking-wider">Latest FPGA Area &amp; Timing</div>
          {latestFpga ? (
            <div className="mt-1 space-y-1 text-xs">
              <div className="flex justify-between">
                <span className="text-slate-400">Stage:</span>
                <span className={latestFpga.success ? "text-emerald-400 font-medium" : "text-rose-400"}>
                  {latestFpga.stage_reached}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">LUTs / FFs:</span>
                <span className="text-slate-200 font-mono">
                  {latestFpga.utilization ? `${latestFpga.utilization.lut_used} / ${latestFpga.utilization.ff_used}` : "N/A"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">WNS Slack:</span>
                <span className="text-sky-300 font-mono">
                  {latestFpga.timing?.wns_ns != null ? `${latestFpga.timing.wns_ns.toFixed(3)} ns` : "N/A"}
                </span>
              </div>
            </div>
          ) : (
            <div className="text-xs text-slate-500 mt-2">No FPGA implementation run recorded yet.</div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Recent Designs */}
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
              <Cpu className="w-4 h-4 text-sky-400" /> Recent Designs
            </h2>
            <button onClick={() => onNavigate("My Projects")} className="text-xs text-sky-400 hover:underline">
              View All
            </button>
          </div>
          <div className="space-y-2">
            {(dashboard?.recent_projects || []).map((p: Project) => (
              <div
                key={p.id}
                onClick={() => {
                  onSelectProject(p);
                  onNavigate("RTL Editor");
                }}
                className="p-2.5 rounded-lg bg-[#121b2d] hover:bg-[#18243b] border border-[#1f2e47] cursor-pointer transition"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-200">{p.name}</span>
                  <span className="text-[11px] font-mono text-sky-400">{p.rtl_filename}</span>
                </div>
                <div className="text-[11px] text-slate-400 truncate mt-0.5">{p.description}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Recent Simulation Runs & Errors */}
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-3">
          <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
            <Activity className="w-4 h-4 text-emerald-400" /> Recent Verification &amp; Errors
          </h2>
          {(dashboard?.recent_simulations || []).length === 0 ? (
            <div className="text-xs text-slate-500">Run a simulation from RTL Editor or Simulation center to see history.</div>
          ) : (
            <div className="space-y-2">
              {(dashboard?.recent_simulations || []).slice(0, 5).map((r: any) => (
                <div key={r.id} className="p-2.5 rounded-lg bg-[#121b2d] border border-[#1f2e47] flex items-center justify-between text-xs">
                  <div>
                    <div className="font-medium text-slate-200">{r.project_name}</div>
                    <div className="text-[11px] text-slate-400">{r.duration_ms.toFixed(1)} ms</div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
                      r.verification_status === "PASS"
                        ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                        : "bg-rose-500/15 text-rose-300 border border-rose-500/30"
                    }`}
                  >
                    {r.verification_status}
                  </span>
                </div>
              ))}
            </div>
          )}

          {(dashboard?.recent_errors || []).length > 0 && (
            <div className="pt-2 border-t border-[#1d2b42] space-y-1.5">
              <div className="text-[11px] text-amber-400 font-semibold flex items-center gap-1">
                <AlertTriangle className="w-3.5 h-3.5" /> Recent Errors
              </div>
              {dashboard.recent_errors.slice(0, 2).map((e: any, idx: number) => (
                <div key={idx} className="text-[11px] font-mono text-rose-300 bg-rose-950/30 border border-rose-900/40 rounded p-2 truncate">
                  {e.project}: {e.detail}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Quick-Start Sample Launcher */}
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-3">
          <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
            <FolderPlus className="w-4 h-4 text-purple-400" /> Quick-Start Sample Projects
          </h2>
          <div className="space-y-2">
            {samples.map((s) => (
              <div key={s.key} className="p-2.5 rounded-lg bg-[#121b2d] border border-[#1f2e47] flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-slate-200 truncate">{s.name}</div>
                  <div className="text-[11px] text-slate-400 truncate">{s.expected_outcome}</div>
                </div>
                <button
                  onClick={() => onQuickStartSample(s.key)}
                  className="shrink-0 px-2.5 py-1 rounded bg-sky-500/15 border border-sky-500/35 text-sky-300 hover:bg-sky-500/25 text-[11px] font-medium"
                >
                  Clone
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>

      {!tools?.agent_connected && (
        <div className="rounded-xl bg-amber-950/30 border border-amber-500/40 p-4 flex items-start gap-3 text-xs text-amber-200">
          <Terminal className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
          <div>
            <strong>Local VLSI EDA Agent is offline.</strong> Start it on Windows with{" "}
            <code className="px-1.5 py-0.5 bg-black/40 rounded">python -m agent.main</code> (or run{" "}
            <code className="px-1.5 py-0.5 bg-black/40 rounded">launch_ai_vlsi_lab.bat</code>) so the website can access
            Icarus Verilog, Xilinx Vivado batch/GUI, and FPGA Hardware Manager.
          </div>
        </div>
      )}
    </div>
  );
};
