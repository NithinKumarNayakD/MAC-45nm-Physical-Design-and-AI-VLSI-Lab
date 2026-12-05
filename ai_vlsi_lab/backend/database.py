"""SQLite database layer for AI VLSI LAB projects, code version history, AI debug sessions, and runs."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.samples import get_sample_projects
from src.xdc_manager import extract_module_names

BACKEND_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BACKEND_DIR / "vlsi_lab.db"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_SAMPLE_REQUIREMENTS = {
    "adder_4bit_buggy": (
        "4-bit adder adding two 4-bit unsigned inputs a and b. Must produce the exact 5-bit sum "
        "including carry-out (e.g., A=1111 + B=0001 -> expected=10000 = 16, never 0000)."
    ),
    "adder_4bit_fixed": "4-bit adder with 5-bit [4:0] sum output preserving the carry bit.",
    "full_adder": "1-bit full adder producing sum = a ^ b ^ cin and cout = majority(a, b, cin).",
    "half_adder": "1-bit half adder producing sum = a ^ b and carry = a & b.",
    "counter_4bit": "4-bit synchronous up-counter with active-high reset and enable.",
}


class VLSIDatabase:
    """Thread-safe SQLite helper for projects, version history, AI debug sessions, and runs."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_samples_if_empty()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    design_requirements TEXT NOT NULL DEFAULT '',
                    expected_output TEXT NOT NULL DEFAULT '',
                    rtl_filename TEXT NOT NULL DEFAULT 'design.v',
                    rtl_code TEXT NOT NULL DEFAULT '',
                    extra_files_json TEXT NOT NULL DEFAULT '[]',
                    tb_filename TEXT NOT NULL DEFAULT 'testbench.v',
                    tb_code TEXT NOT NULL DEFAULT '',
                    xdc_text TEXT NOT NULL DEFAULT '',
                    board_key TEXT NOT NULL DEFAULT 'unselected',
                    part_name TEXT NOT NULL DEFAULT '',
                    top_module TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS code_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    version_num INTEGER NOT NULL,
                    label TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'manual',
                    rtl_code TEXT NOT NULL,
                    tb_code TEXT NOT NULL,
                    extra_files_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS agent_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'autonomous',
                    status TEXT NOT NULL DEFAULT 'Reading RTL',
                    current_phase TEXT NOT NULL DEFAULT 'Reading RTL',
                    max_retries INTEGER NOT NULL DEFAULT 5,
                    attempts_used INTEGER NOT NULL DEFAULT 0,
                    original_snapshot_json TEXT NOT NULL DEFAULT '{}',
                    working_snapshot_json TEXT NOT NULL DEFAULT '{}',
                    steps_json TEXT NOT NULL DEFAULT '[]',
                    tool_calls_json TEXT NOT NULL DEFAULT '[]',
                    final_report_json TEXT NOT NULL DEFAULT '{}',
                    verification_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS agent_chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS debug_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    trigger_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    ai_provider TEXT NOT NULL DEFAULT '',
                    ai_model TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    compiler_errors TEXT NOT NULL DEFAULT '',
                    sim_output TEXT NOT NULL DEFAULT '',
                    root_cause TEXT NOT NULL DEFAULT '',
                    simple_explanation TEXT NOT NULL DEFAULT '',
                    suggested_fix_summary TEXT NOT NULL DEFAULT '',
                    why_it_works TEXT NOT NULL DEFAULT '',
                    possible_side_effects TEXT NOT NULL DEFAULT '',
                    relevant_lines_json TEXT NOT NULL DEFAULT '[]',
                    original_rtl TEXT NOT NULL DEFAULT '',
                    corrected_rtl TEXT,
                    corrected_tb TEXT,
                    unified_diff TEXT NOT NULL DEFAULT '',
                    decision TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS simulation_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    compile_passed INTEGER NOT NULL,
                    sim_passed INTEGER NOT NULL,
                    verification_status TEXT NOT NULL,
                    passed_count INTEGER NOT NULL DEFAULT 0,
                    failed_count INTEGER NOT NULL DEFAULT 0,
                    stdout TEXT NOT NULL DEFAULT '',
                    stderr TEXT NOT NULL DEFAULT '',
                    vcd_content TEXT,
                    duration_ms REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS fpga_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    board_key TEXT NOT NULL,
                    part_name TEXT NOT NULL,
                    top_module TEXT NOT NULL,
                    run_mode TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    stage_reached TEXT NOT NULL,
                    stages_json TEXT NOT NULL DEFAULT '[]',
                    utilization_json TEXT,
                    timing_json TEXT,
                    power_json TEXT,
                    bitstream_path TEXT,
                    bitstream_exists INTEGER NOT NULL DEFAULT 0,
                    project_file_path TEXT,
                    errors_json TEXT NOT NULL DEFAULT '[]',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    duration_sec REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS custom_boards (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    board_key TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    vendor TEXT NOT NULL DEFAULT 'Custom',
                    part TEXT NOT NULL,
                    family TEXT NOT NULL DEFAULT 'Custom',
                    default_clock_port TEXT NOT NULL DEFAULT 'clk',
                    default_clock_pin TEXT NOT NULL DEFAULT '',
                    default_clock_mhz REAL NOT NULL DEFAULT 100.0,
                    default_iostandard TEXT NOT NULL DEFAULT 'LVCMOS33',
                    reset_pin TEXT NOT NULL DEFAULT '',
                    input_pins_json TEXT NOT NULL DEFAULT '[]',
                    output_pins_json TEXT NOT NULL DEFAULT '[]',
                    official_xdc TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            # Safe migration if upgrading an older vlsi_lab.db
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(projects)").fetchall()}
            if "design_requirements" not in cols:
                conn.execute("ALTER TABLE projects ADD COLUMN design_requirements TEXT NOT NULL DEFAULT ''")
            if "expected_output" not in cols:
                conn.execute("ALTER TABLE projects ADD COLUMN expected_output TEXT NOT NULL DEFAULT ''")
            if "extra_files_json" not in cols:
                conn.execute("ALTER TABLE projects ADD COLUMN extra_files_json TEXT NOT NULL DEFAULT '[]'")
            cv_cols = {r["name"] for r in conn.execute("PRAGMA table_info(code_versions)").fetchall()}
            if "extra_files_json" not in cv_cols:
                conn.execute("ALTER TABLE code_versions ADD COLUMN extra_files_json TEXT NOT NULL DEFAULT '[]'")

    def _seed_samples_if_empty(self) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM projects").fetchone()
            if row and row["cnt"] > 0:
                return
            now = _utc_now()
            for sample in get_sample_projects():
                mods = extract_module_names(sample.rtl_code)
                top = mods[0] if mods else ""
                reqs = _SAMPLE_REQUIREMENTS.get(sample.key, sample.description)
                cur = conn.execute(
                    """
                    INSERT INTO projects (
                        name, description, design_requirements, rtl_filename, rtl_code, tb_filename, tb_code,
                        xdc_text, board_key, part_name, top_module, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, '', 'unselected', '', ?, ?, ?)
                    """,
                    (
                        sample.name,
                        sample.description,
                        reqs,
                        sample.rtl_filename,
                        sample.rtl_code,
                        sample.tb_filename,
                        sample.tb_code,
                        top,
                        now,
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO code_versions (project_id, version_num, label, source, rtl_code, tb_code, created_at)
                    VALUES (?, 1, 'Initial Sample', 'initial', ?, ?, ?)
                    """,
                    (cur.lastrowid, sample.rtl_code, sample.tb_code, now),
                )

    def _decode_project_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        extra = json.loads(row.pop("extra_files_json", "[]") or "[]")
        row["extra_files"] = extra if isinstance(extra, list) else []
        mods: List[str] = extract_module_names(row.get("rtl_code") or "")
        for f in row["extra_files"]:
            if isinstance(f, dict) and f.get("role", "rtl") == "rtl" and f.get("code"):
                for m in extract_module_names(f["code"]):
                    if m not in mods:
                        mods.append(m)
        row["discovered_modules"] = mods
        return row

    def list_projects(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC, id DESC").fetchall()
            return [self._decode_project_row(dict(r)) for r in rows]

    def get_project(self, project_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            return self._decode_project_row(dict(row)) if row else None

    def create_project(
        self,
        name: str,
        description: str = "",
        design_requirements: str = "",
        expected_output: str = "",
        rtl_filename: str = "design.v",
        rtl_code: str = "",
        tb_filename: str = "testbench.v",
        tb_code: str = "",
        top_module: str = "",
        extra_files: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        now = _utc_now()
        extras = extra_files or []
        if not top_module and rtl_code:
            mods = extract_module_names(rtl_code)
            top_module = mods[0] if mods else ""
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO projects (
                    name, description, design_requirements, expected_output, rtl_filename, rtl_code,
                    extra_files_json, tb_filename, tb_code, xdc_text, board_key, part_name, top_module,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', 'unselected', '', ?, ?, ?)
                """,
                (
                    name,
                    description,
                    design_requirements,
                    expected_output,
                    rtl_filename,
                    rtl_code,
                    json.dumps(extras),
                    tb_filename,
                    tb_code,
                    top_module,
                    now,
                    now,
                ),
            )
            proj_id = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO code_versions (project_id, version_num, label, source, rtl_code, tb_code, extra_files_json, created_at)
                VALUES (?, 1, 'Initial Version', 'initial', ?, ?, ?, ?)
                """,
                (proj_id, rtl_code, tb_code, json.dumps(extras), now),
            )
        created = self.get_project(proj_id)
        assert created is not None
        return created

    def update_project(self, project_id: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        allowed = {
            "name",
            "description",
            "design_requirements",
            "expected_output",
            "rtl_filename",
            "rtl_code",
            "extra_files",
            "tb_filename",
            "tb_code",
            "xdc_text",
            "board_key",
            "part_name",
            "top_module",
        }
        updates: Dict[str, Any] = {}
        for k, v in fields.items():
            if k not in allowed or v is None:
                continue
            if k == "extra_files":
                updates["extra_files_json"] = json.dumps(v)
            else:
                updates[k] = v
        if not updates:
            return self.get_project(project_id)
        if "rtl_code" in updates and "top_module" not in updates:
            mods = extract_module_names(updates["rtl_code"])
            existing = self.get_project(project_id)
            if mods and (not existing or existing.get("top_module") not in mods):
                updates["top_module"] = mods[0]
        updates["updated_at"] = _utc_now()
        assignments = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [project_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE projects SET {assignments} WHERE id = ?", values)
        return self.get_project(project_id)

    def delete_project(self, project_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return cur.rowcount > 0

    # --- Version History & Backups ---
    def save_code_version(
        self,
        project_id: int,
        rtl_code: str,
        tb_code: str,
        label: str,
        source: str = "manual",
        extra_files: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        now = _utc_now()
        extras_json = json.dumps(extra_files or [])
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version_num), 0) AS max_v FROM code_versions WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            next_v = int(row["max_v"]) + 1 if row else 1
            cur = conn.execute(
                """
                INSERT INTO code_versions (project_id, version_num, label, source, rtl_code, tb_code, extra_files_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (project_id, next_v, label, source, rtl_code, tb_code, extras_json, now),
            )
            saved = conn.execute("SELECT * FROM code_versions WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._decode_version_row(dict(saved))

    def _decode_version_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        extra = json.loads(row.pop("extra_files_json", "[]") or "[]")
        row["extra_files"] = extra if isinstance(extra, list) else []
        return row

    def list_code_versions(self, project_id: int, limit: int = 30) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM code_versions WHERE project_id = ? ORDER BY version_num DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
            return [self._decode_version_row(dict(r)) for r in rows]

    def get_code_version(self, project_id: int, version_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM code_versions WHERE project_id = ? AND id = ?",
                (project_id, version_id),
            ).fetchone()
            return self._decode_version_row(dict(row)) if row else None

    def restore_previous_version(self, project_id: int, to_original: bool = False) -> Optional[Dict[str, Any]]:
        proj = self.get_project(project_id)
        if not proj:
            return None
        versions = self.list_code_versions(project_id, limit=100)
        if not versions:
            return None
        if to_original:
            target = versions[-1]
        else:
            target = next(
                (
                    v
                    for v in versions
                    if v["rtl_code"] != proj["rtl_code"]
                    or v["tb_code"] != proj["tb_code"]
                    or v.get("extra_files", []) != proj.get("extra_files", [])
                ),
                versions[0],
            )
        update_payload: Dict[str, Any] = {"rtl_code": target["rtl_code"], "tb_code": target["tb_code"]}
        if target.get("extra_files") is not None:
            update_payload["extra_files"] = target["extra_files"]
        self.update_project(project_id, update_payload)
        self.save_code_version(
            project_id,
            target["rtl_code"],
            target["tb_code"],
            label=f"Reverted to v{target['version_num']}",
            source="reverted",
            extra_files=target.get("extra_files", []),
        )
        return self.get_project(project_id)

    # --- Autonomous Universal Agent Runs & Chat History ---
    def _decode_agent_run(self, row: Dict[str, Any]) -> Dict[str, Any]:
        for col, dest, default in (
            ("original_snapshot_json", "original_snapshot", {}),
            ("working_snapshot_json", "working_snapshot", {}),
            ("steps_json", "steps", []),
            ("tool_calls_json", "tool_calls", []),
            ("final_report_json", "final_report", {}),
            ("verification_json", "verification", {}),
        ):
            raw = row.pop(col, None)
            try:
                row[dest] = json.loads(raw) if raw else default
            except json.JSONDecodeError:
                row[dest] = default
        return row

    def create_agent_run(
        self,
        project_id: int,
        mode: str,
        max_retries: int,
        original_snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        now = _utc_now()
        snap_json = json.dumps(original_snapshot)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO agent_runs (
                    project_id, mode, status, current_phase, max_retries, attempts_used,
                    original_snapshot_json, working_snapshot_json, steps_json, tool_calls_json,
                    final_report_json, verification_json, created_at, updated_at
                ) VALUES (?, ?, 'Reading RTL', 'Reading RTL', ?, 0, ?, ?, '[]', '[]', '{}', '{}', ?, ?)
                """,
                (project_id, mode, max_retries, snap_json, snap_json, now, now),
            )
            row = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._decode_agent_run(dict(row))

    def update_agent_run(self, run_id: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        mapping = {
            "status": "status",
            "current_phase": "current_phase",
            "attempts_used": "attempts_used",
            "working_snapshot": "working_snapshot_json",
            "steps": "steps_json",
            "tool_calls": "tool_calls_json",
            "final_report": "final_report_json",
            "verification": "verification_json",
        }
        updates: Dict[str, Any] = {}
        for k, v in fields.items():
            if k not in mapping:
                continue
            col = mapping[k]
            updates[col] = json.dumps(v) if col.endswith("_json") else v
        if not updates:
            return self.get_agent_run(run_id)
        updates["updated_at"] = _utc_now()
        assignments = ", ".join(f"{k} = ?" for k in updates)
        with self._connect() as conn:
            conn.execute(f"UPDATE agent_runs SET {assignments} WHERE id = ?", list(updates.values()) + [run_id])
            row = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
            return self._decode_agent_run(dict(row)) if row else None

    def get_agent_run(self, run_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
            return self._decode_agent_run(dict(row)) if row else None

    def list_agent_runs(self, project_id: int, limit: int = 15) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_runs WHERE project_id = ? ORDER BY id DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
            return [self._decode_agent_run(dict(r)) for r in rows]

    def add_chat_message(
        self,
        project_id: int,
        role: str,
        content: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO agent_chat_messages (project_id, role, content, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (project_id, role, content, json.dumps(metadata or {}), now),
            )
            row = conn.execute("SELECT * FROM agent_chat_messages WHERE id = ?", (cur.lastrowid,)).fetchone()
            d = dict(row)
            d["metadata"] = json.loads(d.pop("metadata_json", "{}") or "{}")
            return d

    def list_chat_messages(self, project_id: int, limit: int = 40) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_chat_messages WHERE project_id = ? ORDER BY id ASC LIMIT ?",
                (project_id, limit),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["metadata"] = json.loads(d.pop("metadata_json", "{}") or "{}")
                out.append(d)
            return out

    def clear_chat_messages(self, project_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM agent_chat_messages WHERE project_id = ?", (project_id,))

    # --- AI Debug Sessions ---
    def record_debug_session(self, project_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO debug_sessions (
                    project_id, trigger_type, status, ai_provider, ai_model, error_message,
                    compiler_errors, sim_output, root_cause, simple_explanation, suggested_fix_summary,
                    why_it_works, possible_side_effects, relevant_lines_json, original_rtl,
                    corrected_rtl, corrected_tb, unified_diff, decision, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    data.get("trigger_type", "manual"),
                    data.get("status", "FAILED"),
                    data.get("ai_provider", ""),
                    data.get("ai_model", ""),
                    data.get("error_message", ""),
                    data.get("compiler_errors", ""),
                    data.get("sim_output", ""),
                    data.get("root_cause", ""),
                    data.get("simple_explanation", ""),
                    data.get("suggested_fix_summary", ""),
                    data.get("why_it_works", ""),
                    data.get("possible_side_effects", ""),
                    json.dumps(data.get("relevant_lines", [])),
                    data.get("original_rtl", ""),
                    data.get("corrected_rtl"),
                    data.get("corrected_tb"),
                    data.get("unified_diff", ""),
                    data.get("decision", "pending"),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM debug_sessions WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._decode_debug_row(dict(row))

    def update_debug_decision(self, session_id: int, decision: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            conn.execute("UPDATE debug_sessions SET decision = ? WHERE id = ?", (decision, session_id))
            row = conn.execute("SELECT * FROM debug_sessions WHERE id = ?", (session_id,)).fetchone()
            return self._decode_debug_row(dict(row)) if row else None

    def list_debug_sessions(self, project_id: Optional[int] = None, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if project_id is not None:
                rows = conn.execute(
                    "SELECT * FROM debug_sessions WHERE project_id = ? ORDER BY id DESC LIMIT ?",
                    (project_id, limit),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM debug_sessions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [self._decode_debug_row(dict(r)) for r in rows]

    def _decode_debug_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        row["relevant_lines"] = json.loads(row.pop("relevant_lines_json", "[]") or "[]")
        return row

    # --- Simulation & FPGA Runs ---
    def record_simulation_run(
        self,
        project_id: int,
        compile_passed: bool,
        sim_passed: bool,
        verification_status: str,
        passed_count: int,
        failed_count: int,
        stdout: str,
        stderr: str,
        vcd_content: Optional[str],
        duration_ms: float,
    ) -> Dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO simulation_runs (
                    project_id, compile_passed, sim_passed, verification_status,
                    passed_count, failed_count, stdout, stderr, vcd_content, duration_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    int(compile_passed),
                    int(sim_passed),
                    verification_status,
                    passed_count,
                    failed_count,
                    stdout,
                    stderr,
                    vcd_content,
                    duration_ms,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM simulation_runs WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def list_simulation_runs(self, project_id: Optional[int] = None, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if project_id is not None:
                rows = conn.execute(
                    """
                    SELECT sr.*, p.name AS project_name
                    FROM simulation_runs sr
                    JOIN projects p ON p.id = sr.project_id
                    WHERE sr.project_id = ?
                    ORDER BY sr.id DESC LIMIT ?
                    """,
                    (project_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT sr.*, p.name AS project_name
                    FROM simulation_runs sr
                    JOIN projects p ON p.id = sr.project_id
                    ORDER BY sr.id DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_latest_simulation_run(self, project_id: int) -> Optional[Dict[str, Any]]:
        runs = self.list_simulation_runs(project_id=project_id, limit=1)
        return runs[0] if runs else None

    def record_fpga_run(self, project_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        now = _utc_now()
        util = payload.get("utilization_impl") or payload.get("utilization_synth")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO fpga_runs (
                    project_id, board_key, part_name, top_module, run_mode, success,
                    stage_reached, stages_json, utilization_json, timing_json, power_json,
                    bitstream_path, bitstream_exists, project_file_path, errors_json, warnings_json,
                    duration_sec, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    payload.get("board_key", ""),
                    payload.get("part_name", ""),
                    payload.get("top_module", ""),
                    payload.get("run_mode", "full_bitstream"),
                    int(bool(payload.get("success", False))),
                    payload.get("stage_reached", "NOT_STARTED"),
                    json.dumps(payload.get("stages", [])),
                    json.dumps(util) if util else None,
                    json.dumps(payload.get("timing")) if payload.get("timing") else None,
                    json.dumps(payload.get("power")) if payload.get("power") else None,
                    payload.get("bitstream_path"),
                    int(bool(payload.get("bitstream_exists", False))),
                    payload.get("project_file_path"),
                    json.dumps(payload.get("errors", [])),
                    json.dumps(payload.get("warnings", [])),
                    float(payload.get("duration_sec", 0.0)),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM fpga_runs WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._decode_fpga_row(dict(row))

    def _decode_fpga_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        row["success"] = bool(row.get("success"))
        row["bitstream_exists"] = bool(row.get("bitstream_exists"))
        row["stages"] = json.loads(row.pop("stages_json", "[]") or "[]")
        row["utilization"] = json.loads(row.pop("utilization_json", "null") or "null")
        row["timing"] = json.loads(row.pop("timing_json", "null") or "null")
        row["power"] = json.loads(row.pop("power_json", "null") or "null")
        row["errors"] = json.loads(row.pop("errors_json", "[]") or "[]")
        row["warnings"] = json.loads(row.pop("warnings_json", "[]") or "[]")
        return row

    def list_fpga_runs(self, project_id: Optional[int] = None, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if project_id is not None:
                rows = conn.execute(
                    """
                    SELECT fr.*, p.name AS project_name
                    FROM fpga_runs fr
                    JOIN projects p ON p.id = fr.project_id
                    WHERE fr.project_id = ?
                    ORDER BY fr.id DESC LIMIT ?
                    """,
                    (project_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT fr.*, p.name AS project_name
                    FROM fpga_runs fr
                    JOIN projects p ON p.id = fr.project_id
                    ORDER BY fr.id DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            return [self._decode_fpga_row(dict(r)) for r in rows]

    # --- Custom User-Saved FPGA Boards ---
    def save_custom_board(self, data: Dict[str, Any]) -> Dict[str, Any]:
        now = _utc_now()
        board_key = str(data["board_key"]).strip()
        in_pins = json.dumps(data.get("input_pins", []))
        out_pins = json.dumps(data.get("output_pins", []))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO custom_boards (
                    board_key, name, vendor, part, family, default_clock_port, default_clock_pin,
                    default_clock_mhz, default_iostandard, reset_pin, input_pins_json, output_pins_json,
                    official_xdc, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(board_key) DO UPDATE SET
                    name=excluded.name,
                    vendor=excluded.vendor,
                    part=excluded.part,
                    family=excluded.family,
                    default_clock_port=excluded.default_clock_port,
                    default_clock_pin=excluded.default_clock_pin,
                    default_clock_mhz=excluded.default_clock_mhz,
                    default_iostandard=excluded.default_iostandard,
                    reset_pin=excluded.reset_pin,
                    input_pins_json=excluded.input_pins_json,
                    output_pins_json=excluded.output_pins_json,
                    official_xdc=excluded.official_xdc,
                    notes=excluded.notes
                """,
                (
                    board_key,
                    data.get("name", board_key),
                    data.get("vendor", "Custom"),
                    data["part"],
                    data.get("family", "Custom"),
                    data.get("default_clock_port", "clk"),
                    data.get("default_clock_pin", ""),
                    float(data.get("default_clock_mhz", 100.0)),
                    data.get("default_iostandard", "LVCMOS33"),
                    data.get("reset_pin", ""),
                    in_pins,
                    out_pins,
                    data.get("official_xdc", ""),
                    data.get("notes", ""),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM custom_boards WHERE board_key = ?", (board_key,)).fetchone()
            return self._decode_custom_board(dict(row))

    def _decode_custom_board(self, row: Dict[str, Any]) -> Dict[str, Any]:
        row["input_pins"] = json.loads(row.pop("input_pins_json", "[]") or "[]")
        row["output_pins"] = json.loads(row.pop("output_pins_json", "[]") or "[]")
        return row

    def list_custom_boards(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM custom_boards ORDER BY id DESC").fetchall()
            return [self._decode_custom_board(dict(r)) for r in rows]

    def get_custom_board(self, board_key: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM custom_boards WHERE board_key = ?", (board_key,)).fetchone()
            return self._decode_custom_board(dict(row)) if row else None

    def delete_custom_board(self, board_key: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM custom_boards WHERE board_key = ?", (board_key,))
            return cur.rowcount > 0
