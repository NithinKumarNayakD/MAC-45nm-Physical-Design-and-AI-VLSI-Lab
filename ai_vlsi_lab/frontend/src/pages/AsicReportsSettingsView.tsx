import React, { useState } from "react";
import { BarChart3, CheckCircle2, Layers, Settings as SettingsIcon } from "lucide-react";
import { api } from "../api";
import type { ToolsStatus } from "../types";

export const AsicView: React.FC<{ tools: ToolsStatus | null }> = ({ tools }) => {
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-100">ASIC Implementation (Cadence Integration Readiness)</h1>
        <p className="text-xs text-slate-400">
          Real Local EDA Agent detection for Cadence Genus, Innovus, and Xcelium — never simulated or faked.
        </p>
      </div>

      <div
        className={`rounded-xl p-5 border space-y-2 ${
          tools?.cadence?.available
            ? "bg-emerald-950/25 border-emerald-500/40"
            : "bg-[#0e1523] border-[#1d2b42]"
        }`}
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
          <Layers className="w-4 h-4 text-sky-400" />
          Cadence Toolchain Status:{" "}
          <span className={tools?.cadence?.available ? "text-emerald-400" : "text-amber-300"}>
            {tools?.cadence?.available ? "Detected" : "Not Installed / Not Configured"}
          </span>
        </div>
        <p className="text-xs text-slate-300">
          {tools?.cadence?.message || "Cadence tools were not detected on this Windows workstation."}
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
        {[
          { step: "1. Cadence Genus", desc: "RTL-to-Gate synthesis using Liberty (.lib) standard cell libraries and SDC timing constraints." },
          { step: "2. Cadence Innovus", desc: "Floorplanning, clock-tree synthesis (CTS), placement, routing, and GDSII physical export." },
          { step: "3. Static Timing & Signoff", desc: "Tempus STA, DRC/LVS verification, and post-layout power analysis." },
        ].map((card) => (
          <div key={card.step} className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-1.5">
            <div className="font-semibold text-sky-300">{card.step}</div>
            <div className="text-slate-400">{card.desc}</div>
          </div>
        ))}
      </div>
    </div>
  );
};

export const ReportsView: React.FC<{ reports: { simulation_runs: any[]; fpga_runs: any[] } }> = ({ reports }) => {
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
          <BarChart3 className="w-5 h-5 text-sky-400" /> Verification &amp; Implementation Reports Center
        </h1>
        <p className="text-xs text-slate-400">Real historical runs persisted in SQLite (`backend/vlsi_lab.db`).</p>
      </div>

      <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-3">
        <h2 className="text-sm font-semibold text-slate-200">FPGA Implementation Runs (Utilization &amp; Timing)</h2>
        {reports.fpga_runs.length === 0 ? (
          <div className="text-xs text-slate-500">No FPGA runs recorded yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-slate-400 border-b border-[#1d2b42]">
                <tr>
                  <th className="py-2 pr-4">Project</th>
                  <th className="py-2 pr-4">Part</th>
                  <th className="py-2 pr-4">Stage</th>
                  <th className="py-2 pr-4">LUT / FF</th>
                  <th className="py-2 pr-4">WNS (ns)</th>
                  <th className="py-2">Bitstream</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#172235] font-mono">
                {reports.fpga_runs.map((r) => (
                  <tr key={r.id}>
                    <td className="py-2 pr-4 font-sans text-slate-200">{r.project_name || r.top_module}</td>
                    <td className="py-2 pr-4 text-sky-300">{r.part_name}</td>
                    <td className={`py-2 pr-4 ${r.success ? "text-emerald-400" : "text-rose-400"}`}>{r.stage_reached}</td>
                    <td className="py-2 pr-4 text-slate-300">
                      {r.utilization ? `${r.utilization.lut_used} / ${r.utilization.ff_used}` : "-"}
                    </td>
                    <td className="py-2 pr-4 text-slate-300">{r.timing?.wns_ns != null ? r.timing.wns_ns.toFixed(3) : "-"}</td>
                    <td className="py-2 text-emerald-300">{r.bitstream_exists ? "READY" : "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-3">
        <h2 className="text-sm font-semibold text-slate-200">Simulation &amp; Verification Runs</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-[#1d2b42]">
              <tr>
                <th className="py-2 pr-4">Project</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 pr-4">Passed / Failed</th>
                <th className="py-2 pr-4">Duration</th>
                <th className="py-2">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#172235] font-mono">
              {reports.simulation_runs.map((r) => (
                <tr key={r.id}>
                  <td className="py-2 pr-4 font-sans text-slate-200">{r.project_name}</td>
                  <td className={`py-2 pr-4 font-semibold ${r.verification_status === "PASS" ? "text-emerald-400" : "text-rose-400"}`}>
                    {r.verification_status}
                  </td>
                  <td className="py-2 pr-4 text-slate-300">{r.passed_count} / {r.failed_count}</td>
                  <td className="py-2 pr-4 text-slate-300">{r.duration_ms.toFixed(1)} ms</td>
                  <td className="py-2 text-slate-500">{r.created_at.slice(0, 19)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export const SettingsView: React.FC<{ tools: ToolsStatus | null; onRefreshTools: () => Promise<void> }> = ({
  tools,
  onRefreshTools,
}) => {
  const [vivadoPath, setVivadoPath] = useState(tools?.vivado?.manual_vivado_path || tools?.vivado?.vivado_path || "");
  const [cadenceDir, setCadenceDir] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [errMsg, setErrMsg] = useState("");

  const [aiProvider, setAiProvider] = useState("unconfigured");
  const [aiModel, setAiModel] = useState("gemini-2.5-flash");
  const [aiKey, setAiKey] = useState("");
  const [ollamaUrl, setOllamaUrl] = useState("http://127.0.0.1:11434");
  const [hasKey, setHasKey] = useState(false);
  const [aiSavedMsg, setAiSavedMsg] = useState("");
  const [aiErrMsg, setAiErrMsg] = useState("");

  React.useEffect(() => {
    api
      .getAiSettings()
      .then((cfg) => {
        setAiProvider(cfg.provider || "unconfigured");
        setAiModel(cfg.model_name || "gemini-2.5-flash");
        setOllamaUrl(cfg.ollama_url || "http://127.0.0.1:11434");
        setHasKey(Boolean(cfg.has_api_key));
      })
      .catch(() => {});
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg("");
    setErrMsg("");
    try {
      const res = await api.setVivadoPath(vivadoPath, cadenceDir || undefined);
      setStatusMsg(
        res.vivado_available
          ? `Saved! Verified Vivado: ${res.version || res.vivado_path}`
          : "Configuration saved, but Vivado executable was not detected."
      );
      await onRefreshTools();
    } catch (err: any) {
      setErrMsg(err.message);
    }
  };

  const handleSaveAi = async (e: React.FormEvent) => {
    e.preventDefault();
    setAiSavedMsg("");
    setAiErrMsg("");
    try {
      const res = await api.setAiSettings({
        provider: aiProvider,
        model_name: aiModel,
        api_key: aiKey || undefined,
        ollama_url: ollamaUrl,
      });
      setHasKey(Boolean(res.has_api_key));
      setAiKey("");
      setAiSavedMsg(`Saved AI Debugger configuration (${res.provider} · ${res.model_name}).`);
    } catch (err: any) {
      setAiErrMsg(err.message || "Failed to save AI settings.");
    }
  };

  return (
    <div className="space-y-5 max-w-3xl">
      <div>
        <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
          <SettingsIcon className="w-5 h-5 text-sky-400" /> EDA Toolchain &amp; AI Debugger Settings
        </h1>
        <p className="text-xs text-slate-400">
          Configure AI auto-correction provider, <code>vivado.exe</code> / <code>vivado.bat</code>, and verify Local Agent connectivity.
        </p>
      </div>

      <form onSubmit={handleSaveAi} className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-5 space-y-4 text-xs">
        <div className="text-sm font-semibold text-sky-300">AI Auto-Correction Engine</div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label className="block text-slate-300 font-semibold mb-1">Provider</label>
            <select
              value={aiProvider}
              onChange={(e) => {
                const p = e.target.value;
                setAiProvider(p);
                if (p === "gemini") setAiModel("gemini-2.5-flash");
                else if (p === "openai") setAiModel("gpt-4o-mini");
                else if (p === "ollama") setAiModel("qwen2.5-coder:7b");
              }}
              className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-slate-100"
            >
              <option value="unconfigured">Unconfigured (No AI Key Set)</option>
              <option value="gemini">Google Gemini API</option>
              <option value="openai">OpenAI API</option>
              <option value="ollama">Local Ollama LLM (http://127.0.0.1:11434)</option>
            </select>
          </div>
          <div>
            <label className="block text-slate-300 font-semibold mb-1">Model Name</label>
            <input
              value={aiModel}
              onChange={(e) => setAiModel(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] font-mono text-slate-100"
            />
          </div>
        </div>
        {(aiProvider === "gemini" || aiProvider === "openai") && (
          <div>
            <label className="block text-slate-300 font-semibold mb-1">
              API Key {hasKey && <span className="text-emerald-400">(Saved on server)</span>}
            </label>
            <input
              type="password"
              value={aiKey}
              onChange={(e) => setAiKey(e.target.value)}
              placeholder={hasKey ? "Leave blank to keep existing key" : "Paste your API key..."}
              className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] font-mono text-slate-100"
            />
          </div>
        )}
        {aiProvider === "ollama" && (
          <div>
            <label className="block text-slate-300 font-semibold mb-1">Ollama Base URL</label>
            <input
              value={ollamaUrl}
              onChange={(e) => setOllamaUrl(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] font-mono text-slate-100"
            />
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <button type="submit" className="px-4 py-2 rounded-lg bg-purple-500 hover:bg-purple-400 text-slate-950 font-semibold">
            Save AI Settings
          </button>
          <button
            type="button"
            onClick={async () => {
              setAiSavedMsg("");
              setAiErrMsg("");
              const r = await api.testAiSettings();
              if (r.ok) setAiSavedMsg(r.message);
              else setAiErrMsg(r.message);
            }}
            className="px-4 py-2 rounded-lg bg-[#162136] hover:bg-[#1e2d48] border border-[#283b5c] text-slate-100 font-semibold"
          >
            Test AI Connection
          </button>
        </div>
        {aiSavedMsg && <div className="text-emerald-300">{aiSavedMsg}</div>}
        {aiErrMsg && <div className="text-rose-300">{aiErrMsg}</div>}
      </form>

      <form onSubmit={handleSave} className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-5 space-y-4 text-xs">
        <div>
          <label className="block text-slate-300 font-semibold mb-1">
            Manual Vivado Executable Path (<code>vivado.bat</code> or <code>vivado.exe</code>)
          </label>
          <input
            value={vivadoPath}
            onChange={(e) => setVivadoPath(e.target.value)}
            placeholder="e.g., D:\Xilinx\Vivado\2018.2\bin\vivado.bat"
            className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] font-mono text-slate-100"
          />
          <p className="text-[11px] text-slate-500 mt-1">Leave blank to use automatic detection (PATH, C:\Xilinx, D:\Xilinx).</p>
        </div>

        <div>
          <label className="block text-slate-300 font-semibold mb-1">Cadence Bin Directory (Optional Future ASIC)</label>
          <input
            value={cadenceDir}
            onChange={(e) => setCadenceDir(e.target.value)}
            placeholder="e.g., /tools/cadence/bin"
            className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] font-mono text-slate-100"
          />
        </div>

        <button type="submit" className="px-4 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold">
          Save &amp; Verify Toolchain
        </button>

        {statusMsg && (
          <div className="p-2.5 rounded bg-emerald-950/30 border border-emerald-500/40 text-emerald-300 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4" /> {statusMsg}
          </div>
        )}
        {errMsg && <div className="p-2.5 rounded bg-rose-950/30 border border-rose-500/40 text-rose-300">{errMsg}</div>}
      </form>

      <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 text-xs space-y-1.5 font-mono">
        <div className="text-slate-400 font-sans font-semibold mb-1">Detected Local Paths</div>
        <div>Agent Connected: <span className="text-sky-300">{String(tools?.agent_connected)}</span></div>
        <div>iverilog: <span className="text-slate-200">{tools?.iverilog?.iverilog_path || "Not found"}</span></div>
        <div>vvp: <span className="text-slate-200">{tools?.iverilog?.vvp_path || "Not found"}</span></div>
        <div>Vivado: <span className="text-slate-200">{tools?.vivado?.vivado_path || "Not found"}</span></div>
        <div>Workspace: <span className="text-slate-200">{tools?.workspace_dir || "fpga_output/"}</span></div>
      </div>
    </div>
  );
};
