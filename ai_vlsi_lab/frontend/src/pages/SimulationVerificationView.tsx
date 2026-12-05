import React, { useState } from "react";
import { CheckCircle2, Cpu, Download, Play, XCircle } from "lucide-react";
import { WaveformViewer } from "../components/WaveformViewer";
import type { NavSection, Project, SimulationResponse } from "../types";

interface SimVerificationProps {
  mode: "simulation" | "verification";
  project: Project;
  simResponse: SimulationResponse | null;
  onRunSimulation: () => Promise<SimulationResponse>;
  onNavigate: (s: NavSection) => void;
}

export const SimulationVerificationView: React.FC<SimVerificationProps> = ({
  mode,
  project,
  simResponse,
  onRunSimulation,
  onNavigate,
}) => {
  const [busy, setBusy] = useState(false);
  const [rtlChoice, setRtlChoice] = useState<"none" | "finished">("none");

  const run = async () => {
    setBusy(true);
    setRtlChoice("none");
    try {
      await onRunSimulation();
    } finally {
      setBusy(false);
    }
  };

  const ver = simResponse?.verification;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-100">
            {mode === "simulation" ? "Simulation Center" : "Verification Center"}
          </h1>
          <p className="text-xs text-slate-400">
            Compiles {project.rtl_filename} + {project.tb_filename} with <code>iverilog</code> and executes <code>vvp</code>.
          </p>
        </div>
        <button
          onClick={run}
          disabled={busy}
          className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-xs flex items-center gap-1.5 transition"
        >
          <Play className="w-4 h-4" /> {busy ? "Simulating..." : "Compile & Run Testbench"}
        </button>
      </div>

      {!simResponse ? (
        <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-6 text-sm text-slate-400">
          Click <strong>Compile &amp; Run Testbench</strong> to verify functional behavior and inspect logs and waveforms.
        </div>
      ) : (
        <>
          <div
            className={`rounded-xl p-4 border flex items-center justify-between gap-4 ${
              ver?.status === "PASS"
                ? "bg-emerald-950/25 border-emerald-500/45 text-emerald-200"
                : "bg-rose-950/25 border-rose-500/45 text-rose-200"
            }`}
          >
            <div className="flex items-center gap-3">
              {ver?.status === "PASS" ? (
                <CheckCircle2 className="w-6 h-6 text-emerald-400" />
              ) : (
                <XCircle className="w-6 h-6 text-rose-400" />
              )}
              <div>
                <div className="text-sm font-bold">Verification Verdict: {ver?.status}</div>
                <div className="text-xs text-slate-300">{ver?.details}</div>
              </div>
            </div>
            <div className="flex gap-4 text-xs font-mono">
              <div>Passed: <span className="text-emerald-300 font-bold">{ver?.passed_count}</span></div>
              <div>Failed: <span className="text-rose-300 font-bold">{ver?.failed_count}</span></div>
              <div>Time: <span className="text-sky-300">{simResponse.run.duration_ms.toFixed(1)} ms</span></div>
            </div>
          </div>

          {mode === "simulation" ? (
            <>
              <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-2">
                <div className="text-xs font-semibold text-slate-300">Digital Waveform Viewer (VCD)</div>
                <WaveformViewer
                  vcd={simResponse.vcd}
                  downloadUrl={simResponse.vcd.available ? `/api/projects/${project.id}/vcd/download` : undefined}
                />
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="rounded-xl bg-[#070b12] border border-[#1d2b42] overflow-hidden">
                  <div className="px-3 py-2 bg-[#0e1523] border-b border-[#1d2b42] text-xs font-semibold text-slate-300">
                    Simulation Output (stdout)
                  </div>
                  <pre className="p-3 text-xs font-mono text-slate-200 whitespace-pre-wrap max-h-72 overflow-auto">
                    {simResponse.run.stdout || "(Empty stdout)"}
                  </pre>
                </div>
                <div className="rounded-xl bg-[#070b12] border border-[#1d2b42] overflow-hidden">
                  <div className="px-3 py-2 bg-[#0e1523] border-b border-[#1d2b42] text-xs font-semibold text-slate-300">
                    Compiler / Simulator Diagnostics (stderr)
                  </div>
                  <pre className="p-3 text-xs font-mono text-rose-300 whitespace-pre-wrap max-h-72 overflow-auto">
                    {simResponse.run.stderr || "(Zero compiler or simulator errors)"}
                  </pre>
                </div>
              </div>
            </>
          ) : (
            <div className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 space-y-3">
              <h2 className="text-sm font-semibold text-slate-200">Testbench Assertion Checks</h2>
              {(ver?.case_results || []).length === 0 ? (
                <div className="text-xs text-slate-400">No individual PASS/FAIL check lines parsed.</div>
              ) : (
                <div className="divide-y divide-[#1a263b] text-xs font-mono">
                  {ver!.case_results!.map((c, idx) => (
                    <div key={idx} className="py-2 flex items-center justify-between gap-3">
                      <span className="text-slate-300">{c.summary}</span>
                      <span
                        className={`px-2 py-0.5 rounded font-semibold ${
                          c.passed ? "bg-emerald-500/15 text-emerald-300" : "bg-rose-500/15 text-rose-300"
                        }`}
                      >
                        {c.passed ? "PASS" : "FAIL"}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Post-PASS FPGA Implementation Prompt */}
          {ver?.status === "PASS" && (
            <div className="rounded-xl bg-[#101a2c] border border-sky-500/40 p-5 space-y-3">
              <div className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <Cpu className="w-4 h-4 text-sky-400" />
                Would you like to implement this design on an FPGA using Xilinx Vivado?
              </div>
              <div className="flex flex-wrap gap-3">
                <button
                  onClick={() => onNavigate("FPGA Implementation")}
                  className="px-4 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-xs transition"
                >
                  1. YES — Proceed with FPGA Implementation
                </button>
                <button
                  onClick={() => setRtlChoice("finished")}
                  className="px-4 py-2 rounded-lg bg-[#162136] hover:bg-[#1e2d48] border border-[#283a59] text-slate-200 font-medium text-xs transition"
                >
                  2. NO — Finish RTL Verification
                </button>
              </div>
              {rtlChoice === "finished" && (
                <div className="pt-2 text-xs text-emerald-300 flex items-center gap-3">
                  <span>RTL Verification complete! Export your verified artifacts:</span>
                  <a
                    href={`data:text/plain;charset=utf-8,${encodeURIComponent(project.rtl_code)}`}
                    download={project.rtl_filename}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300"
                  >
                    <Download className="w-3.5 h-3.5" /> {project.rtl_filename}
                  </a>
                  <a
                    href={`data:text/plain;charset=utf-8,${encodeURIComponent(project.tb_code)}`}
                    download={project.tb_filename}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-sky-500/15 border border-sky-500/35 text-sky-300"
                  >
                    <Download className="w-3.5 h-3.5" /> {project.tb_filename}
                  </a>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
};
