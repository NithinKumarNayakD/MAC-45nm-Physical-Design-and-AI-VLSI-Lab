"""HTTP client connecting the FastAPI backend to the Local Windows VLSI EDA Agent."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import httpx

from agent.config import get_or_create_agent_token

DEFAULT_AGENT_URL = os.environ.get("VLSI_AGENT_URL", "http://127.0.0.1:8765")


class LocalAgentClient:
    """Communicates with the localhost-bound, token-authenticated Local VLSI EDA Agent."""

    def __init__(self, base_url: str = DEFAULT_AGENT_URL, token: Optional[str] = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._explicit_token = token

    def _headers(self) -> Dict[str, str]:
        tok = self._explicit_token or get_or_create_agent_token()
        return {"X-Agent-Token": tok}

    def check_health(self) -> Dict[str, Any]:
        try:
            with httpx.Client(timeout=2.5) as client:
                r = client.get(f"{self.base_url}/health")
                if r.status_code == 200:
                    data = r.json()
                    data["connected"] = True
                    return data
        except httpx.HTTPError as exc:
            return {"connected": False, "error": f"Local EDA Agent unreachable at {self.base_url}: {exc}"}
        return {"connected": False, "error": f"Local EDA Agent returned unexpected status at {self.base_url}"}

    def _request(self, method: str, path: str, json_body: Optional[Dict[str, Any]] = None, timeout: float = 30.0) -> Dict[str, Any]:
        try:
            with httpx.Client(timeout=timeout) as client:
                r = client.request(method, f"{self.base_url}{path}", headers=self._headers(), json=json_body)
                if r.status_code >= 400:
                    detail = r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else r.text
                    raise RuntimeError(detail or f"Agent error {r.status_code}")
                return r.json()
        except httpx.HTTPError as exc:
            raise ConnectionError(
                f"Local VLSI EDA Agent is not running at {self.base_url}. Start the local agent first (`python -m agent.main`). ({exc})"
            ) from exc

    def get_tools_status(self) -> Dict[str, Any]:
        return self._request("GET", "/tools", timeout=25.0)

    def set_vivado_path(self, vivado_path: Optional[str], cadence_bin_dir: Optional[str] = None) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/config/vivado-path",
            {"vivado_path": vivado_path, "cadence_bin_dir": cadence_bin_dir},
            timeout=25.0,
        )

    def list_vivado_projects(self) -> Dict[str, Any]:
        return self._request("GET", "/vivado/projects", timeout=10.0)

    def compile_rtl(
        self,
        rtl_code: str,
        rtl_filename: str,
        extra_rtl_files: Optional[List[List[str]]] = None,
        top_module: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/eda/compile",
            {
                "rtl_code": rtl_code,
                "rtl_filename": rtl_filename,
                "extra_rtl_files": extra_rtl_files or [],
                "top_module": top_module,
            },
            timeout=20.0,
        )

    def simulate(
        self,
        rtl_code: str,
        tb_code: str,
        rtl_filename: str,
        tb_filename: str,
        extra_rtl_files: Optional[List[List[str]]] = None,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/eda/simulate",
            {
                "rtl_code": rtl_code,
                "tb_code": tb_code,
                "rtl_filename": rtl_filename,
                "tb_filename": tb_filename,
                "extra_rtl_files": extra_rtl_files or [],
            },
            timeout=25.0,
        )

    def run_vivado(
        self,
        rtl_sources: List[List[str]],
        xdc_text: str,
        project_name: str,
        part_name: str,
        top_module: str,
        run_mode: str = "full_bitstream",
        timeout_sec: int = 300,
        sim_sources: Optional[List[List[str]]] = None,
        sim_top_module: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/vivado/run",
            {
                "rtl_sources": rtl_sources,
                "sim_sources": sim_sources or [],
                "xdc_text": xdc_text,
                "project_name": project_name,
                "part_name": part_name,
                "top_module": top_module,
                "sim_top_module": sim_top_module,
                "run_mode": run_mode,
                "timeout_sec": timeout_sec,
            },
            timeout=float(timeout_sec + 15),
        )

    def simulate_vivado(
        self,
        rtl_sources: List[List[str]],
        sim_sources: List[List[str]],
        project_name: str,
        part_name: str,
        top_module: str,
        sim_top_module: str,
        xdc_text: str = "",
        timeout_sec: int = 300,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/vivado/simulate",
            {
                "rtl_sources": rtl_sources,
                "sim_sources": sim_sources,
                "xdc_text": xdc_text,
                "project_name": project_name,
                "part_name": part_name,
                "top_module": top_module,
                "sim_top_module": sim_top_module,
                "timeout_sec": timeout_sec,
            },
            timeout=float(timeout_sec + 15),
        )

    def launch_vivado_gui(self, action: str, xpr_path: Optional[str] = None) -> Dict[str, Any]:
        return self._request("POST", "/vivado/launch-gui", {"action": action, "xpr_path": xpr_path}, timeout=15.0)

    def detect_hw_targets(self) -> Dict[str, Any]:
        return self._request("POST", "/vivado/hw-detect", {}, timeout=50.0)

    def program_fpga(self, bitstream_path: str, confirmed: bool) -> Dict[str, Any]:
        return self._request("POST", "/vivado/hw-program", {"bitstream_path": bitstream_path, "confirmed": confirmed}, timeout=60.0)
