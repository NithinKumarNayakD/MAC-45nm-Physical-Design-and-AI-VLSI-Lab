import React from "react";
import {
  Activity,
  BarChart3,
  Bot,
  CheckCircle2,
  Code2,
  Cpu,
  FolderKanban,
  LayoutDashboard,
  Layers,
  Settings,
} from "lucide-react";
import type { NavSection, ToolsStatus } from "../types";

interface SidebarProps {
  active: NavSection;
  onSelect: (s: NavSection) => void;
  tools: ToolsStatus | null;
  activeProjectName?: string;
}

const ITEMS: { id: NavSection; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: "Dashboard", icon: LayoutDashboard },
  { id: "My Projects", icon: FolderKanban },
  { id: "RTL Editor", icon: Code2 },
  { id: "AI Debugger", icon: Bot },
  { id: "Simulation", icon: Activity },
  { id: "Verification", icon: CheckCircle2 },
  { id: "FPGA Implementation", icon: Cpu },
  { id: "ASIC Implementation", icon: Layers },
  { id: "Reports", icon: BarChart3 },
  { id: "Settings", icon: Settings },
];

export const Sidebar: React.FC<SidebarProps> = ({ active, onSelect, tools, activeProjectName }) => {
  return (
    <aside className="w-64 shrink-0 bg-[#0c121e] border-r border-[#1b273c] flex flex-col justify-between min-h-screen">
      <div>
        <div className="px-5 py-4 border-b border-[#1b273c]">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-sky-500/20 border border-sky-400/40 flex items-center justify-center text-sky-400 font-bold">
              ⚡
            </div>
            <div>
              <div className="text-sm font-bold tracking-wide text-slate-100">AI VLSI LAB</div>
              <div className="text-[11px] text-slate-400">Universal AI RTL Debugger</div>
            </div>
          </div>
          {activeProjectName && (
            <div className="mt-3 px-2.5 py-1.5 rounded bg-[#121b2d] border border-[#1f2e47] text-[11px] text-slate-300 truncate">
              Project: <span className="text-sky-400 font-medium">{activeProjectName}</span>
            </div>
          )}
        </div>

        <nav className="p-2.5 space-y-1">
          {ITEMS.map(({ id, icon: Icon }) => {
            const selected = active === id;
            return (
              <button
                key={id}
                onClick={() => onSelect(id)}
                className={`w-full flex items-center gap-3 px-3 py-2 rounded-lg text-xs font-medium transition ${
                  selected
                    ? "bg-sky-500/15 text-sky-300 border border-sky-500/35"
                    : "text-slate-400 hover:text-slate-100 hover:bg-[#131c2e] border border-transparent"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{id}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="p-3.5 border-t border-[#1b273c] space-y-2 text-[11px]">
        <div className="text-slate-500 uppercase tracking-wider font-semibold text-[10px]">
          Local EDA Agent
        </div>
        <div className="flex items-center justify-between">
          <span className="text-slate-400">Agent</span>
          <span className={tools?.agent_connected ? "text-emerald-400 font-medium" : "text-rose-400 font-medium"}>
            {tools?.agent_connected ? "● Connected" : "● Offline"}
          </span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-slate-400">Icarus Verilog</span>
          <span className={tools?.iverilog?.available ? "text-emerald-400" : "text-amber-400"}>
            {tools?.iverilog?.available ? "Ready" : "Unavailable"}
          </span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-slate-400">Xilinx Vivado</span>
          <span className={tools?.vivado?.available ? "text-emerald-400" : "text-slate-500"}>
            {tools?.vivado?.available ? "Detected" : "Not Found"}
          </span>
        </div>
      </div>
    </aside>
  );
};
