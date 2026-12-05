import type {
  AgentChatMessage,
  AgentRunRecord,
  BoardInfo,
  CodeVersion,
  DebugReport,
  FpgaRunRecord,
  Project,
  SimulationResponse,
  ToolsStatus,
  VivadoProjectItem,
} from "./types";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) msg = data.detail;
    } catch {
      msg = await res.text();
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getDashboard: () => apiFetch<any>("/api/dashboard"),
  getTools: () => apiFetch<ToolsStatus>("/api/tools"),
  getSamples: () => apiFetch<any[]>("/api/samples"),
  getBoards: () => apiFetch<{ boards: BoardInfo[]; identification_guide: string }>("/api/boards"),
  listProjects: () => apiFetch<Project[]>("/api/projects"),
  getProject: (id: number) =>
    apiFetch<{
      project: Project;
      latest_simulation: any;
      fpga_runs: FpgaRunRecord[];
      versions?: CodeVersion[];
      agent_runs?: AgentRunRecord[];
      chat_messages?: AgentChatMessage[];
    }>(`/api/projects/${id}`),
  createProject: (payload: Partial<Project> & { sample_key?: string }) =>
    apiFetch<Project>("/api/projects", { method: "POST", body: JSON.stringify(payload) }),
  updateProject: (id: number, payload: Partial<Project>) =>
    apiFetch<Project>(`/api/projects/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteProject: (id: number) =>
    apiFetch<{ deleted: boolean }>(`/api/projects/${id}`, { method: "DELETE" }),
  explainRtl: (id: number) => apiFetch<any>(`/api/projects/${id}/explain-rtl`, { method: "POST" }),
  compileProject: (id: number) => apiFetch<any>(`/api/projects/${id}/compile`, { method: "POST" }),
  simulateProject: (id: number) => apiFetch<SimulationResponse>(`/api/projects/${id}/simulate`, { method: "POST" }),
  debugProject: (id: number) => apiFetch<DebugReport>(`/api/projects/${id}/debug`, { method: "POST" }),
  verifyFix: (id: number, rtl_code: string, tb_code?: string) =>
    apiFetch<any>(`/api/projects/${id}/verify-fix`, {
      method: "POST",
      body: JSON.stringify({ rtl_code, tb_code }),
    }),
  aiDiagnose: (
    id: number,
    payload: { trigger_type: string; compiler_errors?: string; simulation_output?: string; design_requirements?: string }
  ) => apiFetch<any>(`/api/projects/${id}/ai-diagnose`, { method: "POST", body: JSON.stringify(payload) }),
  aiAccept: (
    id: number,
    payload: { session_id?: number; corrected_rtl: string; corrected_tb?: string | null; verify_after_apply?: boolean }
  ) => apiFetch<any>(`/api/projects/${id}/ai-accept`, { method: "POST", body: JSON.stringify(payload) }),
  aiReject: (id: number, session_id: number) =>
    apiFetch<any>(`/api/projects/${id}/ai-reject`, { method: "POST", body: JSON.stringify({ session_id }) }),
  listVersions: (id: number) => apiFetch<any[]>(`/api/projects/${id}/versions`),
  saveVersion: (id: number, label: string) =>
    apiFetch<any>(`/api/projects/${id}/versions/save`, { method: "POST", body: JSON.stringify({ label }) }),
  undoVersion: (id: number) => apiFetch<any>(`/api/projects/${id}/versions/undo`, { method: "POST" }),
  revertOriginal: (id: number) => apiFetch<any>(`/api/projects/${id}/versions/revert-original`, { method: "POST" }),
  restoreVersion: (id: number, version_id: number) =>
    apiFetch<any>(`/api/projects/${id}/versions/${version_id}/restore`, { method: "POST" }),
  listDebugSessions: (id: number) => apiFetch<any[]>(`/api/projects/${id}/debug-sessions`),
  computeDiff: (id: number, original_code: string, corrected_code: string, filename = "design.v") =>
    apiFetch<any>(`/api/projects/${id}/diff`, {
      method: "POST",
      body: JSON.stringify({ original_code, corrected_code, filename }),
    }),
  autoXdc: (
    id: number,
    payload: { board_key: string; custom_part?: string; top_module?: string; pin_assignments?: Record<string, string> }
  ) => apiFetch<any>(`/api/projects/${id}/fpga/auto-xdc`, { method: "POST", body: JSON.stringify(payload) }),
  runFpga: (
    id: number,
    payload: { board_key: string; part_name?: string; top_module?: string; xdc_text?: string; run_mode: string; project_name?: string }
  ) => apiFetch<any>(`/api/projects/${id}/fpga/run`, { method: "POST", body: JSON.stringify(payload) }),
  listVivadoProjects: () =>
    apiFetch<{ projects: VivadoProjectItem[]; agent_error?: string }>("/api/vivado/projects"),
  launchVivadoGui: (action: string, xpr_path?: string) =>
    apiFetch<any>("/api/vivado/launch-gui", {
      method: "POST",
      body: JSON.stringify({ action, xpr_path }),
    }),
  detectHwTargets: () => apiFetch<any>("/api/vivado/hw-detect", { method: "POST" }),
  programFpga: (bitstream_path: string, confirmed: boolean) =>
    apiFetch<any>("/api/vivado/hw-program", {
      method: "POST",
      body: JSON.stringify({ bitstream_path, confirmed }),
    }),
  setVivadoPath: (vivado_path: string, cadence_bin_dir?: string) =>
    apiFetch<any>("/api/settings/vivado-path", {
      method: "POST",
      body: JSON.stringify({ vivado_path, cadence_bin_dir }),
    }),
  getAiSettings: () => apiFetch<any>("/api/settings/ai"),
  setAiSettings: (payload: { provider: string; model_name: string; api_key?: string; ollama_url?: string }) =>
    apiFetch<any>("/api/settings/ai", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  testAiSettings: () => apiFetch<any>("/api/settings/ai/test", { method: "POST" }),
  saveCustomBoard: (payload: {
    name: string;
    vendor?: string;
    part: string;
    family?: string;
    default_clock_port?: string;
    default_clock_pin?: string;
    default_clock_mhz?: number;
    default_iostandard?: string;
    reset_pin?: string;
    input_pins?: string[];
    output_pins?: string[];
    official_xdc?: string;
    notes?: string;
  }) => apiFetch<any>("/api/boards/custom", { method: "POST", body: JSON.stringify(payload) }),
  deleteCustomBoard: (boardKey: string) =>
    apiFetch<{ deleted: boolean }>(`/api/boards/custom/${encodeURIComponent(boardKey)}`, { method: "DELETE" }),
  aiDiagnoseFpga: (id: number, fpga_run_id?: number) =>
    apiFetch<any>(`/api/projects/${id}/fpga/ai-diagnose`, {
      method: "POST",
      body: JSON.stringify({ fpga_run_id }),
    }),
  getReports: () => apiFetch<{ simulation_runs: any[]; fpga_runs: FpgaRunRecord[] }>("/api/reports"),

  // Single Central Autonomous AI Agent
  startAgentRun: (
    id: number,
    payload: {
      mode: "autonomous" | "interactive";
      max_retries?: number;
      user_guidance?: string;
      auto_apply_verified?: boolean;
      wait?: boolean;
    }
  ) => apiFetch<AgentRunRecord>(`/api/projects/${id}/agent/run`, { method: "POST", body: JSON.stringify(payload) }),
  listAgentRuns: (id: number) => apiFetch<AgentRunRecord[]>(`/api/projects/${id}/agent/runs`),
  getAgentRun: (id: number, runId: number) => apiFetch<AgentRunRecord>(`/api/projects/${id}/agent/runs/${runId}`),
  applyAgentRun: (id: number, runId: number, verify_after = true) =>
    apiFetch<any>(`/api/projects/${id}/agent/runs/${runId}/apply`, {
      method: "POST",
      body: JSON.stringify({ verify_after }),
    }),
  rejectAgentRun: (id: number, runId: number) =>
    apiFetch<any>(`/api/projects/${id}/agent/runs/${runId}/reject`, { method: "POST" }),
  getAgentChat: (id: number) => apiFetch<AgentChatMessage[]>(`/api/projects/${id}/agent/chat`),
  sendAgentChat: (id: number, message: string) =>
    apiFetch<{ status: string; reply: AgentChatMessage; proposed_patch?: any }>(`/api/projects/${id}/agent/chat`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  generateRtl: (
    id: number,
    payload: {
      prompt: string;
      run_auto_debug?: boolean;
      max_retries?: number;
      hdl_standard?: string;
      wait?: boolean;
    }
  ) =>
    apiFetch<any>(`/api/projects/${id}/agent/generate-rtl`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  validateVivadoTb: (id: number) =>
    apiFetch<any>(`/api/projects/${id}/vivado/testbench/validate`, { method: "POST" }),
  generateVivadoTb: (id: number, payload: { force_regenerate?: boolean; wait?: boolean } = {}) =>
    apiFetch<any>(`/api/projects/${id}/vivado/testbench/generate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  runVivadoSimulation: (
    id: number,
    payload: {
      board_key?: string;
      part_name?: string;
      top_module?: string;
      sim_top_module?: string;
      project_name?: string;
      xdc_text?: string;
      max_retries?: number;
      wait?: boolean;
    }
  ) =>
    apiFetch<any>(`/api/projects/${id}/vivado/simulate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  clearAgentChat: (id: number) => apiFetch<{ cleared: boolean }>(`/api/projects/${id}/agent/chat`, { method: "DELETE" }),
};
