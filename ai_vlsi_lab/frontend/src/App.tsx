import React, { useEffect, useState } from "react";
import { api } from "./api";
import { Sidebar } from "./components/Sidebar";
import { AsicView, ReportsView, SettingsView } from "./pages/AsicReportsSettingsView";
import { DashboardView } from "./pages/DashboardView";
import { DebuggerView } from "./pages/DebuggerView";
import { FpgaView } from "./pages/FpgaView";
import { ProjectsView } from "./pages/ProjectsView";
import { RtlEditorView } from "./pages/RtlEditorView";
import { SimulationVerificationView } from "./pages/SimulationVerificationView";
import type { BoardInfo, NavSection, Project, RealAIDiagnosis, SimulationResponse, ToolsStatus } from "./types";

export function App() {
  const [section, setSection] = useState<NavSection>("Dashboard");
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [dashboard, setDashboard] = useState<any>(null);
  const [tools, setTools] = useState<ToolsStatus | null>(null);
  const [samples, setSamples] = useState<any[]>([]);
  const [boards, setBoards] = useState<BoardInfo[]>([]);
  const [simResponse, setSimResponse] = useState<SimulationResponse | null>(null);
  const [aiDiagnosis, setAiDiagnosis] = useState<RealAIDiagnosis | null>(null);
  const [reports, setReports] = useState<{ simulation_runs: any[]; fpga_runs: any[] }>({
    simulation_runs: [],
    fpga_runs: [],
  });

  const refreshAll = async () => {
    const [projList, dash, smps, brd, t] = await Promise.all([
      api.listProjects(),
      api.getDashboard(),
      api.getSamples(),
      api.getBoards(),
      api.getTools(),
    ]);
    setProjects(projList);
    setDashboard(dash);
    setSamples(smps);
    setBoards(brd.boards || []);
    setTools(t);
    if (!activeProject && projList.length > 0) {
      setActiveProject(projList[0]);
    }
  };

  useEffect(() => {
    refreshAll().catch(console.error);
  }, []);

  useEffect(() => {
    if (section === "Reports") {
      api.getReports().then(setReports).catch(console.error);
    } else if (section === "Dashboard") {
      api.getDashboard().then(setDashboard).catch(console.error);
    }
  }, [section]);

  const handleSaveProject = async (fields: Partial<Project>) => {
    if (!activeProject) return;
    const updated = await api.updateProject(activeProject.id, fields);
    setActiveProject(updated);
    setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
  };

  const handleProjectReplaced = (updated: Project) => {
    setActiveProject(updated);
    setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
  };

  const handleRunSim = async () => {
    if (!activeProject) throw new Error("No active project.");
    const res = await api.simulateProject(activeProject.id);
    setSimResponse(res);
    api.getDashboard().then(setDashboard).catch(console.error);
    return res;
  };

  return (
    <div className="min-h-screen flex bg-[#090d16] text-slate-100">
      <Sidebar active={section} onSelect={setSection} tools={tools} activeProjectName={activeProject?.name} />
      <main className="flex-1 p-6 overflow-y-auto max-w-[1600px]">
        {section === "Dashboard" && (
          <DashboardView
            dashboard={dashboard}
            tools={tools}
            samples={samples}
            onNavigate={setSection}
            onSelectProject={(p) => {
              setActiveProject(p);
              setSimResponse(null);
              setAiDiagnosis(null);
            }}
            onQuickStartSample={async (sampleKey) => {
              const created = await api.createProject({ name: "", sample_key: sampleKey });
              setProjects((prev) => [created, ...prev]);
              setActiveProject(created);
              setSimResponse(null);
              setAiDiagnosis(null);
              setSection("RTL Editor");
            }}
          />
        )}

        {section === "My Projects" && (
          <ProjectsView
            projects={projects}
            activeProjectId={activeProject?.id ?? null}
            samples={samples}
            onSelect={(p) => {
              setActiveProject(p);
              setSimResponse(null);
              setAiDiagnosis(null);
            }}
            onNavigate={setSection}
            onCreate={async (payload) => {
              const created = await api.createProject(payload);
              setProjects((prev) => [created, ...prev]);
              setActiveProject(created);
              setSimResponse(null);
              setAiDiagnosis(null);
              setSection("RTL Editor");
            }}
            onDelete={async (id) => {
              await api.deleteProject(id);
              const next = projects.filter((p) => p.id !== id);
              setProjects(next);
              if (activeProject?.id === id) setActiveProject(next[0] ?? null);
            }}
          />
        )}

        {section === "RTL Editor" && activeProject && (
          <RtlEditorView
            project={activeProject}
            simResponse={simResponse}
            aiDiagnosis={aiDiagnosis}
            onAiDiagnosisChange={setAiDiagnosis}
            onSave={handleSaveProject}
            onProjectReplaced={handleProjectReplaced}
            onCompile={() => api.compileProject(activeProject.id)}
            onSimulate={handleRunSim}
            onExplain={() => api.explainRtl(activeProject.id)}
            onNavigate={setSection}
          />
        )}

        {section === "AI Debugger" && activeProject && (
          <DebuggerView
            project={activeProject}
            aiDiagnosis={aiDiagnosis}
            onAiDiagnosisChange={setAiDiagnosis}
            onProjectReplaced={handleProjectReplaced}
            onNavigate={setSection}
          />
        )}

        {section === "Simulation" && activeProject && (
          <SimulationVerificationView
            mode="simulation"
            project={activeProject}
            simResponse={simResponse}
            onRunSimulation={handleRunSim}
            onNavigate={setSection}
          />
        )}

        {section === "Verification" && activeProject && (
          <SimulationVerificationView
            mode="verification"
            project={activeProject}
            simResponse={simResponse}
            onRunSimulation={handleRunSim}
            onNavigate={setSection}
          />
        )}

        {section === "FPGA Implementation" && activeProject && (
          <FpgaView
            project={activeProject}
            boards={boards}
            tools={tools}
            onProjectUpdate={handleProjectReplaced}
            onBoardsRefresh={() => api.getBoards().then((b) => setBoards(b.boards || [])).catch(() => {})}
            onNavigate={setSection}
          />
        )}

        {section === "ASIC Implementation" && <AsicView tools={tools} />}
        {section === "Reports" && <ReportsView reports={reports} />}
        {section === "Settings" && (
          <SettingsView
            tools={tools}
            onRefreshTools={async () => setTools(await api.getTools())}
          />
        )}
      </main>
    </div>
  );
}

export default App;
