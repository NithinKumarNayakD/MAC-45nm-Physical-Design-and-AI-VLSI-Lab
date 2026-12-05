import React, { useState } from "react";
import { FolderPlus, Trash2, ArrowRight } from "lucide-react";
import type { NavSection, Project } from "../types";

interface ProjectsViewProps {
  projects: Project[];
  activeProjectId: number | null;
  samples: any[];
  onSelect: (p: Project) => void;
  onNavigate: (s: NavSection) => void;
  onCreate: (payload: { name: string; description: string; sample_key?: string; rtl_code?: string; rtl_filename?: string; tb_code?: string; tb_filename?: string }) => Promise<void>;
  onDelete: (id: number) => Promise<void>;
}

export const ProjectsView: React.FC<ProjectsViewProps> = ({
  projects,
  activeProjectId,
  samples,
  onSelect,
  onNavigate,
  onCreate,
  onDelete,
}) => {
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [sampleKey, setSampleKey] = useState("");
  const [busy, setBusy] = useState(false);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() && !sampleKey) return;
    setBusy(true);
    try {
      await onCreate({
        name: name.trim() || "New Verilog Project",
        description: desc.trim(),
        sample_key: sampleKey || undefined,
        rtl_filename: "design.v",
        rtl_code:
          sampleKey
            ? undefined
            : "module my_design(\n    input wire a,\n    input wire b,\n    output wire y\n);\n    assign y = a & b;\nendmodule\n",
        tb_filename: "design_tb.v",
        tb_code:
          sampleKey
            ? undefined
            : "`timescale 1ns/1ps\nmodule my_design_tb;\n    reg a, b; wire y;\n    my_design dut(.a(a), .b(b), .y(y));\n    initial begin\n        a=0; b=0; #10;\n        a=1; b=1; #10;\n        if (y === 1'b1) $display(\"VERIFICATION: PASS\");\n        else $display(\"VERIFICATION: FAIL\");\n        $finish;\n    end\nendmodule\n",
      });
      setName("");
      setDesc("");
      setSampleKey("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-100">My Projects</h1>
        <p className="text-xs text-slate-400">SQLite-backed VLSI designs, testbenches, constraints, and simulation history.</p>
      </div>

      <form onSubmit={handleCreate} className="rounded-xl bg-[#0e1523] border border-[#1d2b42] p-4 grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Project Name</label>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g., 4-bit ALU Design"
            className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
          />
        </div>
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Template / Sample (Optional)</label>
          <select
            value={sampleKey}
            onChange={(e) => setSampleKey(e.target.value)}
            className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
          >
            <option value="">Blank Combinational Template</option>
            {samples.map((s) => (
              <option key={s.key} value={s.key}>
                {s.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Description</label>
          <input
            value={desc}
            onChange={(e) => setDesc(e.target.value)}
            placeholder="Short summary..."
            className="w-full px-3 py-2 rounded-lg bg-[#090e18] border border-[#23334d] text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          disabled={busy}
          className="px-4 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-xs flex items-center justify-center gap-2 transition"
        >
          <FolderPlus className="w-4 h-4" /> Create Project
        </button>
      </form>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {projects.map((p) => {
          const isActive = p.id === activeProjectId;
          return (
            <div
              key={p.id}
              className={`rounded-xl p-4 border transition flex flex-col justify-between gap-3 ${
                isActive ? "bg-[#121d31] border-sky-500/60" : "bg-[#0e1523] border-[#1d2b42]"
              }`}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-100 truncate">{p.name}</h3>
                  {isActive && (
                    <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-sky-500/20 text-sky-300 border border-sky-500/40">
                      ACTIVE
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-400 mt-1 line-clamp-2">{p.description || "No description"}</p>
                <div className="mt-3 text-[11px] font-mono text-slate-400 space-y-0.5">
                  <div>RTL: <span className="text-sky-300">{p.rtl_filename}</span></div>
                  <div>TB: <span className="text-purple-300">{p.tb_filename}</span></div>
                  {p.part_name && <div>FPGA Part: <span className="text-emerald-300">{p.part_name}</span></div>}
                </div>
              </div>

              <div className="flex items-center justify-between pt-2 border-t border-[#1b283d]">
                <button
                  onClick={() => {
                    onSelect(p);
                    onNavigate("RTL Editor");
                  }}
                  className="px-3 py-1.5 rounded bg-sky-500/15 border border-sky-500/35 text-sky-300 hover:bg-sky-500/25 text-xs font-medium flex items-center gap-1"
                >
                  Open IDE <ArrowRight className="w-3.5 h-3.5" />
                </button>
                <button
                  onClick={() => onDelete(p.id)}
                  className="p-1.5 rounded text-slate-500 hover:text-rose-400 hover:bg-rose-950/30 transition"
                  title="Delete project"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
