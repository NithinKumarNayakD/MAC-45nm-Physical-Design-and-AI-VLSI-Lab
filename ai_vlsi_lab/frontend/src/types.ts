export type NavSection =
  | "Dashboard"
  | "My Projects"
  | "RTL Editor"
  | "AI Debugger"
  | "Simulation"
  | "Verification"
  | "FPGA Implementation"
  | "ASIC Implementation"
  | "Reports"
  | "Settings";

export interface ProjectFileItem {
  filename: string;
  code: string;
  role: "rtl" | "tb";
}

export interface Project {
  id: number;
  name: string;
  description: string;
  design_requirements?: string;
  expected_output?: string;
  rtl_filename: string;
  rtl_code: string;
  extra_files?: ProjectFileItem[];
  discovered_modules?: string[];
  tb_filename: string;
  tb_code: string;
  xdc_text: string;
  board_key: string;
  part_name: string;
  top_module: string;
  created_at: string;
  updated_at: string;
}

export interface CompilerMarker {
  file: "rtl" | "tb";
  filename: string;
  line: number;
  severity: "error" | "warning";
  message: string;
  raw: string;
}

export interface RealAIDiagnosis {
  session_id: number;
  status: "COMPLETED" | "NOT_CONFIGURED" | "FAILED";
  provider: string;
  model_name: string;
  error_message?: string;
  root_cause: string;
  relevant_lines: number[];
  simple_explanation: string;
  suggested_fix_summary: string;
  corrected_rtl?: string | null;
  corrected_tb?: string | null;
  why_it_works: string;
  possible_side_effects: string;
  changed_lines?: {
    type: string;
    original_start: number;
    original_end: number;
    corrected_start: number;
    corrected_end: number;
    removed: string[];
    added: string[];
  }[];
  unified_diff: string;
  decision?: string;
  created_at?: string;
}

export interface CodeVersion {
  id: number;
  project_id: number;
  version_num: number;
  label: string;
  source: string;
  rtl_code: string;
  tb_code: string;
  created_at: string;
}

export interface AgentToolCall {
  tool: string;
  timestamp: string;
  success: boolean;
  summary: string;
  output: string;
}

export interface AgentRunRecord {
  id: number;
  project_id: number;
  mode: "autonomous" | "interactive";
  status: string;
  current_phase: string;
  max_retries: number;
  attempts_used: number;
  original_snapshot: {
    rtl_filename: string;
    rtl_code: string;
    tb_filename: string;
    tb_code: string;
    extra_files?: ProjectFileItem[];
    top_module?: string;
    design_requirements?: string;
    expected_output?: string;
  };
  working_snapshot: {
    rtl_filename: string;
    rtl_code: string;
    tb_filename: string;
    tb_code: string;
    extra_files?: ProjectFileItem[];
    top_module?: string;
    design_requirements?: string;
    expected_output?: string;
  };
  steps: {
    attempt: number;
    phase: string;
    action: string;
    summary: string;
    root_cause?: string;
    modified_files?: string[];
    unified_diff?: string;
    result_verdict?: string;
  }[];
  tool_calls: AgentToolCall[];
  final_report: {
    provider?: string;
    model_name?: string;
    error_message?: string;
    root_cause?: string;
    simple_explanation?: string;
    suggested_fix_summary?: string;
    relevant_lines?: number[];
    why_it_works?: string;
    possible_side_effects?: string;
    question_for_user?: string;
    unified_diff?: string;
    changed_lines?: any[];
    tb_unified_diff?: string;
    has_changes?: boolean;
    vivado_ready?: boolean;
  };
  verification: {
    compilation?: "PASS" | "FAIL";
    simulation?: "PASS" | "FAIL" | "NOT_RUN";
    passed_count?: number;
    failed_count?: number;
    total_checks?: number;
    verification?: "VERIFIED" | "FAILED" | "INCOMPLETE";
    details?: string;
    compile_stderr?: string;
    sim_stdout?: string;
    markers?: CompilerMarker[];
    vcd?: VCDData;
    case_results?: { line: string; passed: boolean; summary: string }[];
  };
  created_at: string;
  updated_at: string;
}

export interface AgentChatMessage {
  id: number;
  project_id: number;
  role: "user" | "agent" | "tool";
  content: string;
  metadata?: {
    status?: string;
    has_patch?: boolean;
    run_id?: number;
  };
  created_at: string;
}

export interface ToolsStatus {
  agent_connected: boolean;
  agent_error?: string;
  iverilog: {
    available: boolean;
    iverilog_path?: string;
    vvp_path?: string;
    version?: string;
    error?: string;
  };
  vivado: {
    available: boolean;
    vivado_path?: string;
    manual_vivado_path?: string;
    version?: string;
    install_dir?: string;
    error?: string;
  };
  cadence: {
    available: boolean;
    tools?: Record<string, string>;
    message?: string;
  };
  workspace_dir?: string;
}

export interface DebugFinding {
  category: string;
  severity: "error" | "warning" | "info";
  title: string;
  beginner_explanation: string;
  how_to_fix: string;
  file_label: string;
  line?: number | null;
  matched_text?: string;
}

export interface DebugReport {
  summary: string;
  verification_disclaimer: string;
  is_verified_pass: boolean;
  suggested_rtl?: string | null;
  suggested_tb?: string | null;
  findings: DebugFinding[];
}

export interface VerificationInfo {
  status: "NOT_RUN" | "COMPILE_FAILED" | "SIMULATION_ERROR" | "PASS" | "FAIL" | "INCONCLUSIVE";
  compile_passed: boolean;
  simulation_ran: boolean;
  functional_verified: boolean;
  passed_count: number;
  failed_count: number;
  total_checks: number;
  details: string;
  case_results?: { line: string; passed: boolean; summary: string }[];
}

export interface VCDData {
  available: boolean;
  timescale: string;
  signals: string[];
  rows: Record<string, string>[];
}

export interface SimulationResponse {
  run: {
    id: number;
    project_id: number;
    verification_status: string;
    stdout: string;
    stderr: string;
    duration_ms: number;
    created_at: string;
  };
  compile: {
    success: boolean;
    stdout: string;
    stderr: string;
    duration_ms: number;
    warnings: string[];
  };
  verification: VerificationInfo;
  vcd: VCDData;
  debug_report: DebugReport;
  markers?: CompilerMarker[];
}

export interface BoardInfo {
  key: string;
  name: string;
  vendor: string;
  part: string;
  family: string;
  default_clock_mhz: number;
  default_iostandard: string;
  notes: string;
  has_pin_pool: boolean;
}

export interface VivadoProjectItem {
  name: string;
  xpr_path: string;
  project_dir: string;
  has_synth_dcp: string;
  has_impl_dcp: string;
}

export interface FpgaRunRecord {
  id: number;
  project_id: number;
  project_name?: string;
  board_key: string;
  part_name: string;
  top_module: string;
  run_mode: string;
  success: boolean;
  stage_reached: string;
  stages: { key: string; label: string; status: string; message?: string }[];
  utilization?: {
    lut_used: number;
    lut_avail: number;
    lut_pct: number;
    ff_used: number;
    ff_avail: number;
    ff_pct: number;
    dsp_used: number;
    dsp_avail: number;
    dsp_pct: number;
    bram_used: number;
    bram_avail: number;
    bram_pct: number;
    io_used: number;
    io_avail: number;
    io_pct: number;
  } | null;
  timing?: {
    wns_ns: number | null;
    tns_ns: number | null;
    whs_ns: number | null;
    ths_ns: number | null;
    timing_met: boolean | null;
    critical_path_summary: string;
  } | null;
  power?: {
    available: boolean;
    total_on_chip_w: number | null;
    dynamic_w: number | null;
    static_w: number | null;
  } | null;
  bitstream_path?: string | null;
  bitstream_exists: boolean;
  project_file_path?: string | null;
  errors: string[];
  warnings: string[];
  duration_sec: number;
  created_at: string;
}

export interface AgentToolCall {
  tool: string;
  timestamp: string;
  success: boolean;
  summary: string;
  output: string;
}

export interface AgentRunRecord {
  id: number;
  project_id: number;
  mode: "autonomous" | "interactive";
  status: string;
  current_phase: string;
  max_retries: number;
  attempts_used: number;
  original_snapshot: {
    rtl_filename: string;
    rtl_code: string;
    tb_filename: string;
    tb_code: string;
    extra_files?: ProjectFileItem[];
    top_module?: string;
    design_requirements?: string;
    expected_output?: string;
  };
  working_snapshot: {
    rtl_filename: string;
    rtl_code: string;
    tb_filename: string;
    tb_code: string;
    extra_files?: ProjectFileItem[];
    top_module?: string;
    design_requirements?: string;
    expected_output?: string;
  };
  steps: {
    attempt: number;
    phase: string;
    action: string;
    summary: string;
    root_cause?: string;
    modified_files?: string[];
    unified_diff?: string;
    result_verdict?: string;
  }[];
  tool_calls: AgentToolCall[];
  final_report: {
    provider?: string;
    model_name?: string;
    error_message?: string;
    root_cause?: string;
    simple_explanation?: string;
    suggested_fix_summary?: string;
    relevant_lines?: number[];
    why_it_works?: string;
    possible_side_effects?: string;
    question_for_user?: string;
    unified_diff?: string;
    changed_lines?: any[];
    tb_unified_diff?: string;
    has_changes?: boolean;
    vivado_ready?: boolean;
  };
  verification: {
    compilation?: "PASS" | "FAIL";
    simulation?: "PASS" | "FAIL" | "NOT_RUN";
    passed_count?: number;
    failed_count?: number;
    total_checks?: number;
    verification?: "VERIFIED" | "FAILED" | "INCOMPLETE";
    details?: string;
    compile_stderr?: string;
    sim_stdout?: string;
    markers?: CompilerMarker[];
    vcd?: VCDData;
    case_results?: { line: string; passed: boolean; summary: string }[];
  };
  created_at: string;
  updated_at: string;
}

export interface AgentChatMessage {
  id: number;
  project_id: number;
  role: "user" | "agent" | "tool";
  content: string;
  metadata?: {
    status?: string;
    has_patch?: boolean;
    run_id?: number;
  };
  created_at: string;
}
