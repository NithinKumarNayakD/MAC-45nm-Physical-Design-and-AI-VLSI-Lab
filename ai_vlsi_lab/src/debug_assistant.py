"""Rule-based RTL Debug Assistant with a clean interface for future AI API integration."""

from __future__ import annotations

import difflib
import json
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .models import DebugContext, DebugFinding, DebugReport, VerificationStatus

_MODULE_DECL_RE = re.compile(r"\bmodule\s+([A-Za-z_][A-Za-z0-9_$]*)\s*(?:#\s*\([^)]*\))?\s*\((.*?)\)\s*;", re.DOTALL)
_MODULE_NAME_ONLY_RE = re.compile(r"\bmodule\s+([A-Za-z_][A-Za-z0-9_$]*)\b")
_INST_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_$]*)\s+([A-Za-z_][A-Za-z0-9_$]*)\s*\(", re.MULTILINE)
_PORT_DECL_RE = re.compile(
    r"\b(input|output|inout)\s+(?:(wire|reg)\s+)?(?:\[(\d+)\s*:\s*(\d+)\]\s*)?([A-Za-z_][A-Za-z0-9_$]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_$]*)*)"
)
_SIGNAL_DECL_RE = re.compile(
    r"\b(?:wire|reg)\s+(?:\[(\d+)\s*:\s*(\d+)\]\s*)?([A-Za-z_][A-Za-z0-9_$]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_$]*)*)"
)
_ASSIGN_ADD_RE = re.compile(
    r"(?:\bassign\s+)?([A-Za-z_][A-Za-z0-9_$]*)\s*<?=\s*([A-Za-z_][A-Za-z0-9_$]*)\s*\+\s*([A-Za-z_][A-Za-z0-9_$]*)\s*;"
)
_IVERILOG_LINE_RE = re.compile(r"^([^:\n]+\.v):(\d+):\s*(error|warning|syntax error)?\s*:?\s*(.+)$", re.IGNORECASE)

_VERILOG_KEYWORDS = {
    "module",
    "endmodule",
    "input",
    "output",
    "inout",
    "wire",
    "reg",
    "assign",
    "always",
    "initial",
    "begin",
    "end",
    "if",
    "else",
    "case",
    "endcase",
    "for",
    "while",
    "posedge",
    "negedge",
    "integer",
    "parameter",
    "localparam",
    "task",
    "endtask",
    "function",
    "endfunction",
    "generate",
    "endgenerate",
}


class BaseDebugBackend(ABC):
    """Abstract debug engine interface allowing drop-in replacement with an AI API backend."""

    name: str = "BaseBackend"

    @abstractmethod
    def analyze(self, context: DebugContext) -> DebugReport:
        """Analyze RTL, testbench, compilation errors, and simulation results."""


def build_ai_prompt(context: DebugContext) -> str:
    """Format a structured prompt for future LLM/AI API backends (Gemini, OpenAI, etc.)."""
    compile_err = context.compile_result.stderr if context.compile_result else "Not run"
    sim_out = context.simulation_result.stdout if context.simulation_result else "Not run"
    verdict = context.verification_result.status.value if context.verification_result else "NOT_RUN"

    return (
        "You are a VLSI RTL Verification & Debugging Assistant for beginners.\n"
        f"Verification Status: {verdict}\n\n"
        f"=== RTL ({context.rtl_filename}) ===\n{context.rtl_code}\n\n"
        f"=== TESTBENCH ({context.tb_filename}) ===\n{context.tb_code or '(None provided)'}\n\n"
        f"=== COMPILER OUTPUT ===\n{compile_err or '(Clean)'}\n\n"
        f"=== SIMULATION OUTPUT ===\n{sim_out or '(None)'}\n\n"
        "Explain all syntax, elaboration, bit-width, or functional issues in plain beginner-friendly language "
        "and propose corrected Verilog code without claiming verification succeeded unless all checks passed."
    )


class AIDebugBackend(BaseDebugBackend):
    """Real LLM-powered RTL Debugger supporting Gemini, OpenAI, and local Ollama with rule-based fallback."""

    name = "AI RTL Debugger (LLM + Rule Verification)"

    def __init__(
        self,
        provider: str = "rule_based",
        api_key: Optional[str] = None,
        model_name: str = "gemini-2.5-flash",
        ollama_url: str = "http://127.0.0.1:11434",
    ) -> None:
        self.provider = (provider or "rule_based").lower().strip()
        self.api_key = (api_key or "").strip() or None
        self.model_name = model_name
        self.ollama_url = ollama_url.rstrip("/")
        self._fallback = RuleBasedDebugBackend()

    def analyze(self, context: DebugContext) -> DebugReport:
        if self.provider == "rule_based":
            return self._fallback.analyze(context)

        if self.provider in {"gemini", "openai"} and not self.api_key:
            rep = self._fallback.analyze(context)
            rep.findings.append(
                DebugFinding(
                    category="AI Provider",
                    severity="info",
                    title=f"{self.provider.title()} API key not configured",
                    beginner_explanation="Using offline rule-based debugging because no API key is saved in Settings.",
                    how_to_fix="Add your API key in Settings -> AI Debugger Provider to enable LLM auto-correction for arbitrary logic bugs.",
                )
            )
            return rep

        prompt = (
            build_ai_prompt(context)
            + "\n\nRespond ONLY with valid JSON matching this exact schema:\n"
            '{"summary": string, "findings": [{"category": string, "severity": "error"|"warning"|"info", '
            '"line": int|null, "file_label": "RTL"|"Testbench", "title": string, '
            '"beginner_explanation": string, "how_to_fix": string}], '
            '"corrected_rtl": string|null, "corrected_tb": string|null}'
        )

        try:
            raw_json = self._call_llm_json(prompt)
            findings = [
                DebugFinding(
                    category=str(item.get("category", "AI Diagnosis")),
                    severity=str(item.get("severity", "error")) if item.get("severity") in {"error", "warning", "info"} else "error",
                    line=item.get("line") if isinstance(item.get("line"), int) else None,
                    file_label="Testbench" if item.get("file_label") == "Testbench" else "RTL",
                    title=str(item.get("title", "Issue detected")),
                    beginner_explanation=str(item.get("beginner_explanation", "")),
                    how_to_fix=str(item.get("how_to_fix", "")),
                )
                for item in raw_json.get("findings", [])
                if isinstance(item, dict)
            ]
            ver = context.verification_result
            is_pass = bool(ver and ver.functional_verified)
            corr_rtl = raw_json.get("corrected_rtl")
            corr_tb = raw_json.get("corrected_tb")
            if isinstance(corr_rtl, str) and corr_rtl.strip() == context.rtl_code.strip():
                corr_rtl = None
            if isinstance(corr_tb, str) and corr_tb.strip() == context.tb_code.strip():
                corr_tb = None

            return DebugReport(
                backend_name=f"{self.provider.title()} ({self.model_name})",
                summary=str(raw_json.get("summary") or "AI diagnosis completed."),
                findings=findings,
                suggested_rtl=corr_rtl if isinstance(corr_rtl, str) and corr_rtl.strip() else None,
                suggested_tb=corr_tb if isinstance(corr_tb, str) and corr_tb.strip() else None,
                verification_disclaimer=(
                    "Verified: compilation succeeded and all testbench checks passed."
                    if is_pass
                    else "NOT VERIFIED: AI-suggested changes must pass Icarus Verilog compilation and testbench simulation."
                ),
                is_verified_pass=is_pass,
            )
        except Exception as exc:
            rep = self._fallback.analyze(context)
            rep.findings.append(
                DebugFinding(
                    category="AI Fallback",
                    severity="warning",
                    title=f"AI request fell back to rule-based debugger ({self.provider})",
                    beginner_explanation=f"Could not reach `{self.provider}` API: {exc}",
                    how_to_fix="Check your API key, model name, or network/Ollama status in Settings.",
                )
            )
            return rep

    def _call_llm_json(self, prompt: str) -> Dict[str, Any]:
        if self.provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
            }
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text)

        if self.provider == "openai":
            url = "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": self.model_name,
                "response_format": {"type": "json_object"},
                "temperature": 0.1,
                "messages": [{"role": "user", "content": prompt}],
            }
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(url, headers={"Authorization": f"Bearer {self.api_key}"}, json=payload)
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"]
                return json.loads(text)

        if self.provider == "ollama":
            url = f"{self.ollama_url}/api/chat"
            payload = {
                "model": self.model_name,
                "format": "json",
                "stream": False,
                "messages": [{"role": "user", "content": prompt}],
            }
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                text = resp.json()["message"]["content"]
                return json.loads(text)

        raise ValueError(f"Unsupported AI provider `{self.provider}`")


FutureAIDebugBackend = AIDebugBackend


def _strip_comments(code: str) -> str:
    """Remove // and /* */ comments while preserving line count."""
    code = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), code, flags=re.DOTALL)
    return re.sub(r"//.*", "", code)


def _parse_signal_widths(code: str) -> Dict[str, Tuple[int, str]]:
    """Return a map of signal_name -> (bit_width, kind_hint) from RTL declarations."""
    clean = _strip_comments(code)
    widths: Dict[str, Tuple[int, str]] = {}

    for match in _PORT_DECL_RE.finditer(clean):
        direction, reg_or_wire, msb, lsb, names = match.groups()
        width = abs(int(msb) - int(lsb)) + 1 if msb is not None and lsb is not None else 1
        kind = f"{direction} {reg_or_wire or 'wire'}".strip()
        for raw_name in names.split(","):
            name = raw_name.strip()
            if name:
                widths[name] = (width, kind)

    for match in _SIGNAL_DECL_RE.finditer(clean):
        msb, lsb, names = match.groups()
        width = abs(int(msb) - int(lsb)) + 1 if msb is not None and lsb is not None else 1
        for raw_name in names.split(","):
            name = raw_name.strip()
            if name and name not in widths:
                widths[name] = (width, "internal")

    return widths


def _extract_module_names(code: str) -> List[str]:
    clean = _strip_comments(code)
    return _MODULE_NAME_ONLY_RE.findall(clean)


def _extract_module_ports(code: str) -> List[str]:
    clean = _strip_comments(code)
    m = _MODULE_DECL_RE.search(clean)
    if not m:
        return []
    header_ports = m.group(2)
    ports: List[str] = []
    for chunk in header_ports.split(","):
        tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_$]*", chunk)
        if tokens:
            candidate = tokens[-1]
            if candidate not in _VERILOG_KEYWORDS:
                ports.append(candidate)
    return ports


def _find_missing_port_comma_line(code: str, approx_line: Optional[int]) -> Optional[int]:
    """Detect a port declaration inside `module (...)` missing a trailing comma."""
    lines = code.splitlines()
    if not lines or not approx_line:
        return None
    # Check if approx_line is preceded by a port line without `,` inside header
    for idx in range(max(0, approx_line - 3), min(len(lines), approx_line)):
        cur = _strip_comments(lines[idx]).strip()
        if re.match(r"^(?:input|output|inout)\b", cur) and not cur.endswith((",", ");", ";", "(")):
            return idx + 1
    return None


def _apply_port_comma_fix(code: str, line_num: int) -> str:
    lines = code.splitlines()
    idx = line_num - 1
    if 0 <= idx < len(lines):
        raw = lines[idx]
        if "//" in raw:
            before, comment = raw.split("//", 1)
            lines[idx] = f"{before.rstrip()}, // {comment.lstrip()}"
        else:
            lines[idx] = f"{raw.rstrip()},"
    return "\n".join(lines) + ("\n" if code.endswith("\n") else "")


def _find_missing_semicolon_line(code: str, approx_line: Optional[int]) -> Optional[int]:
    """Scan lines near `approx_line` (or entire file) for a statement likely missing a semicolon."""
    lines = code.splitlines()
    if not lines:
        return None

    candidates = (
        range(max(0, approx_line - 4), min(len(lines), approx_line + 1))
        if approx_line
        else range(len(lines))
    )

    statement_start_re = re.compile(
        r"^\s*(?:assign|wire|reg|input|output|inout|integer|localparam|parameter|\$display|\$finish|\$dumpfile|\$dumpvars|[A-Za-z_][A-Za-z0-9_$]*\s*(?:<=|=))"
    )
    for idx in candidates:
        stripped = _strip_comments(lines[idx]).strip()
        if not stripped:
            continue
        if stripped.endswith((";", ",", "(", "{", "begin", "end", "endmodule")):
            continue
        if stripped.startswith(("module ", "always", "initial", "if", "else", "for", "case", "`")):
            continue
        if statement_start_re.search(stripped):
            return idx + 1
    return None


def _apply_semicolon_fix(code: str, line_num: int) -> str:
    lines = code.splitlines()
    idx = line_num - 1
    if 0 <= idx < len(lines):
        raw = lines[idx]
        if "//" in raw:
            before, comment = raw.split("//", 1)
            lines[idx] = f"{before.rstrip()}; // {comment.lstrip()}"
        else:
            lines[idx] = f"{raw.rstrip()};"
    return "\n".join(lines) + ("\n" if code.endswith("\n") else "")


def _apply_carry_width_fix(rtl_code: str, target_sig: str, old_width: int) -> str:
    """Widen `output [old_width-1:0] target_sig` to `[old_width:0]` for carry preservation."""
    pattern = re.compile(
        rf"(\boutput\s+(?:(?:wire|reg)\s+)?)\[{old_width - 1}\s*:\s*0\](\s+{re.escape(target_sig)}\b)"
    )
    updated, count = pattern.subn(rf"\g<1>[{old_width}:0]\g<2>", rtl_code, count=1)
    if count > 0:
        return updated

    # Fallback: non-ANSI port list where `output [3:0] sum;` is inside module body
    body_pattern = re.compile(
        rf"(\b(?:output|reg|wire)\s+)\[{old_width - 1}\s*:\s*0\](\s+{re.escape(target_sig)}\b)"
    )
    updated, _ = body_pattern.subn(rf"\g<1>[{old_width}:0]\g<2>", rtl_code, count=1)
    return updated


class RuleBasedDebugBackend(BaseDebugBackend):
    """Deterministic, beginner-friendly Verilog error explainer and fix recommender."""

    name = "Rule-Based Verilog Debugger (v1)"

    def analyze(self, context: DebugContext) -> DebugReport:
        findings: List[DebugFinding] = []
        suggested_rtl: Optional[str] = None
        suggested_tb: Optional[str] = None

        rtl_modules = _extract_module_names(context.rtl_code)
        rtl_ports = _extract_module_ports(context.rtl_code)
        rtl_widths = _parse_signal_widths(context.rtl_code)

        comp = context.compile_result
        if comp is None and context.simulation_result is not None:
            comp = context.simulation_result.compile_result

        # 1. Analyze compiler stderr errors & warnings
        if comp and comp.stderr:
            self._analyze_compiler_output(
                comp.stderr,
                context,
                findings,
                rtl_modules,
                rtl_ports,
            )

        # 2. Static structural & RTL bug checks (even when iverilog silently creates implicit nets)
        self._check_block_balance(context.rtl_code, "RTL", findings)
        self._check_undeclared_rtl_signals(context.rtl_code, rtl_widths, rtl_modules, findings)
        self._check_rtl_assignment_rules(context.rtl_code, rtl_widths, findings)
        if context.tb_code.strip():
            self._check_block_balance(context.tb_code, "Testbench", findings)
            self._check_tb_module_instantiation(context, rtl_modules, rtl_ports, findings)

        # 3. Static carry-width / bit-width bug detection
        carry_fix_target = self._check_carry_width_bug(context, rtl_widths, findings)
        if carry_fix_target is not None:
            sig_name, old_width = carry_fix_target
            candidate_rtl = _apply_carry_width_fix(context.rtl_code, sig_name, old_width)
            if candidate_rtl != context.rtl_code:
                suggested_rtl = candidate_rtl

        # 4. Simulation failure inspection (even if RTL static heuristic didn't trigger)
        if context.simulation_result and context.simulation_result.stdout:
            self._analyze_simulation_output(context.simulation_result.stdout, findings)

        # 5. Generate concrete suggested code fixes for common beginner syntax/type issues
        suggested_rtl = self._build_suggested_rtl(context, findings, seed_rtl=suggested_rtl)
        if suggested_tb is None:
            suggested_tb = self._build_suggested_tb(context, rtl_modules, findings)

        # 6. Truthful verification status summary & disclaimer
        ver = context.verification_result
        is_verified_pass = bool(ver and ver.functional_verified)
        if is_verified_pass:
            summary = "No active errors detected. Testbench verification PASSED."
            disclaimer = "Verified: compilation succeeded and all testbench checks passed."
        elif comp and not comp.success:
            summary = f"Compilation failed with {len([f for f in findings if f.severity == 'error']) or 1} issue(s) to fix."
            disclaimer = "NOT VERIFIED: Code failed to compile. Suggested fixes must be re-compiled and tested."
        elif ver and ver.status == VerificationStatus.FAIL:
            summary = "Code compiled, but functional verification FAILED. Review logic and bit-width findings below."
            disclaimer = "VERIFICATION FAILED: Compilation succeeded, but simulation outputs did not match expected values."
        elif findings:
            summary = f"Found {len(findings)} potential issue(s) or beginner tips to review."
            disclaimer = "NOT VERIFIED: Static analysis and/or compilation alone does not prove functional correctness."
        elif comp and comp.success:
            summary = "Compilation succeeded with no syntax errors, but functional correctness is not yet verified."
            disclaimer = "NOT VERIFIED: Run a self-checking testbench in Simulation to verify behavior."
        else:
            summary = "Ready to analyze. Compile RTL or run simulation for full diagnostics."
            disclaimer = "NOT VERIFIED: No compilation or testbench verification has been run yet."

        return DebugReport(
            backend_name=self.name,
            summary=summary,
            findings=findings,
            suggested_rtl=suggested_rtl,
            suggested_tb=suggested_tb,
            verification_disclaimer=disclaimer,
            is_verified_pass=is_verified_pass,
        )

    def _analyze_compiler_output(
        self,
        stderr: str,
        context: DebugContext,
        findings: List[DebugFinding],
        rtl_modules: List[str],
        rtl_ports: List[str],
    ) -> None:
        rtl_base = context.rtl_filename or "design.v"
        tb_base = context.tb_filename or "testbench.v"

        for raw_line in stderr.splitlines():
            line_text = raw_line.strip()
            low_raw = line_text.lower()
            if (
                not line_text
                or "give up" in low_raw
                or "error(s) during elaboration" in low_raw
                or "these modules were missing" in low_raw
                or re.match(r"^\*+$", line_text)
                or re.match(r"^[A-Za-z_][A-Za-z0-9_$]*\s+referenced\s+\d+\s+times\.?$", line_text)
            ):
                continue

            match = _IVERILOG_LINE_RE.match(line_text)
            file_name = match.group(1) if match else ""
            line_num = int(match.group(2)) if match else None
            msg = match.group(4).strip() if match else line_text

            if file_name and tb_base and file_name.lower() == tb_base.lower():
                file_label = "Testbench"
            elif file_name and rtl_base and file_name.lower() == rtl_base.lower():
                file_label = "RTL"
            else:
                file_label = "Testbench" if "_tb" in file_name.lower() else "RTL"

            low = msg.lower()

            # Duplicate declaration (`'x' has already been declared in this scope` + `It was declared here`)
            if "already been declared" in low:
                sig_m = re.search(r"[`']([A-Za-z_][A-Za-z0-9_$]*)[`']", msg)
                sig = sig_m.group(1) if sig_m else "signal"
                findings.append(
                    DebugFinding(
                        category="Duplicate Declaration",
                        severity="error",
                        line=line_num,
                        file_label=file_label,
                        title=f"Signal `{sig}` is declared more than once",
                        beginner_explanation=(
                            f"`{sig}` was declared multiple times in the same module (including line {line_num or '?'}). "
                            "Verilog only allows each signal (`wire` or `reg`) to be declared once."
                        ),
                        how_to_fix=f"Keep one declaration of `{sig}` (keeping the bit-width / `signed` version) and remove the duplicate line.",
                        matched_text=line_text,
                    )
                )
            elif "it was declared here" in low:
                # Merge the original declaration line into the preceding Duplicate Declaration finding
                dup_target = next(
                    (f for f in reversed(findings) if f.category == "Duplicate Declaration" and f.file_label == file_label),
                    None,
                )
                if dup_target and line_num:
                    dup_target.beginner_explanation += f" First declared at line {line_num}."
                    dup_target.how_to_fix = (
                        f"Remove the redundant declaration (line {line_num} or {dup_target.line}) so only one remains."
                    )
                continue
            # Undeclared signal
            elif "unable to bind wire/reg" in low or "not declared" in low or "implicit definition" in low:
                sig_m = re.search(r"[`']([A-Za-z_][A-Za-z0-9_$]*)[`']", msg) or re.search(
                    r"\b(?:wire|reg|variable|signal)\s+([A-Za-z_][A-Za-z0-9_$]*)", msg, re.IGNORECASE
                ) or re.search(r"\b([A-Za-z_][A-Za-z0-9_$]*)\b", msg)
                sig = sig_m.group(1) if sig_m else "signal"
                findings.append(
                    DebugFinding(
                        category="Undeclared Signal",
                        severity="error",
                        line=line_num,
                        file_label=file_label,
                        title=f"Signal `{sig}` is not declared",
                        beginner_explanation=(
                            f"Verilog tried to use `{sig}`, but it was never declared as a `wire`, `reg`, or port. "
                            "In Verilog, every signal (especially multi-bit buses) should be explicitly declared before use."
                        ),
                        how_to_fix=f"Declare `wire {sig};` (for continuous assignments/outputs) or `reg {sig};` (for `always`/`initial` blocks), or fix any typo.",
                        matched_text=line_text,
                    )
                )
            # Missing module / unknown module type
            elif "unknown module type" in low or ("module" in low and "not found" in low):
                mod_m = re.search(r"type\s*:?\s*([A-Za-z_][A-Za-z0-9_$]*)", msg, re.IGNORECASE)
                mod_name = mod_m.group(1) if mod_m else "unknown"
                close = difflib.get_close_matches(mod_name, rtl_modules, n=1, cutoff=0.5)
                hint = (
                    f"Did you mean `{close[0]}` (which is defined in your RTL)?"
                    if close
                    else "Make sure the RTL module file is included and the module name matches exactly (Verilog is case-sensitive)."
                )
                findings.append(
                    DebugFinding(
                        category="Missing / Misnamed Module",
                        severity="error",
                        line=line_num,
                        file_label=file_label,
                        title=f"Module `{mod_name}` could not be found",
                        beginner_explanation=(
                            f"The compiler saw an instantiation of `{mod_name}`, but no `module {mod_name}` definition exists in the compiled files. "
                            "This usually happens because of a typo in the module name or a missing `.v` file."
                        ),
                        how_to_fix=hint,
                        matched_text=line_text,
                    )
                )
            # Port connection errors
            elif "port" in low and (
                "not found" in low or "too many" in low or "cannot connect" in low or "mismatch" in low or "unbound" in low
            ):
                ports_hint = f" Declared RTL ports: `{', '.join(rtl_ports)}`." if rtl_ports else ""
                findings.append(
                    DebugFinding(
                        category="Incorrect Port Connection",
                        severity="error",
                        line=line_num,
                        file_label=file_label,
                        title="Module port connection mismatch",
                        beginner_explanation=(
                            "The port names or number/order of connections in your module instantiation do not match the module's port list."
                            + ports_hint
                        ),
                        how_to_fix="Use named port connections like `.port_name(signal_name)` and verify every port name and bit width matches.",
                        matched_text=line_text,
                    )
                )
            # reg vs wire assignment error
            elif "not a valid l-value" in low or "cannot be driven by primitives or continuous assignment" in low:
                sig_m = re.search(r"[`']([A-Za-z_][A-Za-z0-9_$]*)[`']", msg) or re.search(
                    r"\b([A-Za-z_][A-Za-z0-9_$]*)\s+is not a valid l-value", msg
                )
                sig_hint = f" for `{sig_m.group(1)}`" if sig_m else ""
                is_assign_err = "continuous assignment" in low or "primitives" in low
                findings.append(
                    DebugFinding(
                        category="reg vs wire Mismatch",
                        severity="error",
                        line=line_num,
                        file_label=file_label,
                        title=f"Invalid assignment target (`reg` vs `wire`){sig_hint}",
                        beginner_explanation=(
                            "In Verilog, `assign` statements and module output connections must drive a `wire`, "
                            "whereas procedural assignments inside `always` or `initial` blocks must drive a `reg`."
                        ),
                        how_to_fix=(
                            "Change `reg` to `wire` because this signal is driven by `assign`."
                            if is_assign_err
                            else "Change `wire` to `reg` (or add `reg` to `output`) because this signal is driven inside `always`/`initial`."
                        ),
                        matched_text=line_text,
                    )
                )
            # Bit-width warning / mismatch
            elif "bit" in low and ("width" in low or "expects" in low or "truncat" in low or "pad" in low):
                findings.append(
                    DebugFinding(
                        category="Bit-Width Mismatch",
                        severity="warning",
                        line=line_num,
                        file_label=file_label,
                        title="Signal bit-width mismatch detected",
                        beginner_explanation=(
                            "Two connected signals or operands have different bit widths. "
                            "If the target is too narrow, upper bits (like a carry bit!) will be silently dropped."
                        ),
                        how_to_fix="Ensure the wire/reg/port widths match on both sides, e.g., `[4:0]` for a 5-bit sum.",
                        matched_text=line_text,
                    )
                )
            # Syntax error / missing semicolon / missing port comma
            elif "syntax error" in low or "invalid module item" in low or "malformed statement" in low:
                target_code = context.tb_code if file_label == "Testbench" else context.rtl_code
                comma_line = _find_missing_port_comma_line(target_code, line_num)
                semi_line = _find_missing_semicolon_line(target_code, line_num)
                if comma_line:
                    findings.append(
                        DebugFinding(
                            category="Missing Port Comma",
                            severity="error",
                            line=comma_line,
                            file_label=file_label,
                            title=f"Missing comma (`,`) in port list near line {comma_line}",
                            beginner_explanation=(
                                f"Port declarations inside `module (...)` must be separated by commas `,`. Line {comma_line} is missing a trailing comma."
                            ),
                            how_to_fix=f"Add `,` at the end of line {comma_line} in {file_label}.",
                            matched_text=line_text,
                        )
                    )
                elif semi_line:
                    findings.append(
                        DebugFinding(
                            category="Missing Semicolon / Syntax",
                            severity="error",
                            line=semi_line,
                            file_label=file_label,
                            title=f"Likely missing semicolon (`;`) near line {semi_line}",
                            beginner_explanation=(
                                f"Verilog reported a syntax error at line {line_num or semi_line}. "
                                f"Often this happens because the previous statement on line {semi_line} forgot its ending semicolon `;`."
                            ),
                            how_to_fix=f"Add `;` at the end of line {semi_line} in {file_label}.",
                            matched_text=line_text,
                        )
                    )
                else:
                    findings.append(
                        DebugFinding(
                            category="Syntax Error",
                            severity="error",
                            line=line_num,
                            file_label=file_label,
                            title=f"Verilog syntax error near line {line_num or '?'}",
                            beginner_explanation=(
                                "The compiler could not parse this statement. Common causes are a missing semicolon `;`, "
                                "missing comma `,` in a port list, or an unclosed parenthesis/block."
                            ),
                            how_to_fix="Inspect the flagged line and the line immediately above it for punctuation typos.",
                            matched_text=line_text,
                        )
                    )
            elif "warning:" in line_text.lower():
                findings.append(
                    DebugFinding(
                        category="Compiler Warning",
                        severity="warning",
                        line=line_num,
                        file_label=file_label,
                        title="Compiler warning",
                        beginner_explanation=f"Icarus Verilog raised a warning: {msg}",
                        how_to_fix="Review the line mentioned and ensure signal widths and sensitivities are explicit.",
                        matched_text=line_text,
                    )
                )
            else:
                findings.append(
                    DebugFinding(
                        category="Compilation Error",
                        severity="error",
                        line=line_num,
                        file_label=file_label,
                        title="Compilation error",
                        beginner_explanation=f"The compiler reported: {msg}",
                        how_to_fix="Check the highlighted line for typos, missing declarations, or port errors.",
                        matched_text=line_text,
                    )
                )

    def _check_block_balance(self, code: str, file_label: str, findings: List[DebugFinding]) -> None:
        clean = _strip_comments(code)
        if not clean.strip():
            return
        mod_count = len(re.findall(r"\bmodule\b", clean))
        endmod_count = len(re.findall(r"\bendmodule\b", clean))
        if mod_count > endmod_count:
            findings.append(
                DebugFinding(
                    category="Unclosed Module",
                    severity="error",
                    file_label=file_label,
                    title="Missing `endmodule` keyword",
                    beginner_explanation=(
                        f"Found {mod_count} `module` declaration(s) but only {endmod_count} `endmodule` keyword(s). "
                        "Every Verilog module must end with `endmodule`."
                    ),
                    how_to_fix=f"Add `endmodule` at the bottom of your {file_label} module.",
                )
            )
        begin_count = len(re.findall(r"\bbegin\b", clean))
        end_count = len(re.findall(r"\bend\b", clean))
        if begin_count != end_count:
            findings.append(
                DebugFinding(
                    category="Unbalanced begin/end",
                    severity="error",
                    file_label=file_label,
                    title=f"Mismatched `begin` ({begin_count}) and `end` ({end_count})",
                    beginner_explanation="Every `begin` block in Verilog must be closed by a matching `end`.",
                    how_to_fix="Check your `always`, `initial`, `if`, and `for` blocks for a missing `begin` or `end`.",
                )
            )

    def _check_tb_module_instantiation(
        self,
        context: DebugContext,
        rtl_modules: List[str],
        rtl_ports: List[str],
        findings: List[DebugFinding],
    ) -> None:
        if not rtl_modules:
            return
        clean_tb = _strip_comments(context.tb_code)
        tb_modules = set(_extract_module_names(clean_tb))
        existing_titles = {f.title for f in findings}

        for mod_name, inst_name in _INST_RE.findall(clean_tb):
            if mod_name in _VERILOG_KEYWORDS or mod_name in tb_modules:
                continue
            if mod_name not in rtl_modules:
                close = difflib.get_close_matches(mod_name, rtl_modules, n=1, cutoff=0.45)
                title = f"Testbench instantiates `{mod_name}`, which is not in RTL"
                if any(mod_name in t for t in existing_titles):
                    continue
                suggestion = (
                    f"Replace `{mod_name} {inst_name}` with `{close[0]} {inst_name}`."
                    if close
                    else f"Available RTL module(s): {', '.join(rtl_modules)}."
                )
                findings.append(
                    DebugFinding(
                        category="Incorrect Module Name",
                        severity="error",
                        file_label="Testbench",
                        title=title,
                        beginner_explanation=(
                            f"Your testbench tries to create an instance `{inst_name}` of module `{mod_name}`, "
                            f"but the RTL defines `{', '.join(rtl_modules)}`."
                        ),
                        how_to_fix=suggestion,
                    )
                )

    def _check_carry_width_bug(
        self,
        context: DebugContext,
        rtl_widths: Dict[str, Tuple[int, str]],
        findings: List[DebugFinding],
    ) -> Optional[Tuple[str, int]]:
        clean_rtl = _strip_comments(context.rtl_code)
        has_carry_port = any(name.lower() in {"cout", "carry", "c_out", "ovf"} for name in rtl_widths)

        for match in _ASSIGN_ADD_RE.finditer(clean_rtl):
            dest, op1, op2 = match.groups()
            if dest not in rtl_widths or op1 not in rtl_widths or op2 not in rtl_widths:
                continue
            w_dest, kind_dest = rtl_widths[dest]
            w_op1, _ = rtl_widths[op1]
            w_op2, _ = rtl_widths[op2]
            max_in = max(w_op1, w_op2)
            if "output" in kind_dest and w_dest == max_in and max_in >= 2 and not has_carry_port:
                max_val = (1 << max_in) - 1
                overflow_sum = max_val + 1
                findings.append(
                    DebugFinding(
                        category="Carry-Width / Overflow Bug",
                        severity="warning",
                        file_label="RTL",
                        title=f"Output `{dest}` ({w_dest}-bit) drops carry bit when adding {max_in}-bit inputs",
                        beginner_explanation=(
                            f"`{op1}` and `{op2}` are {max_in}-bit signals (max value {max_val}). "
                            f"Adding `{max_val} + 1` equals `{overflow_sum}` (`{max_in + 1}'b1{'0' * max_in}`), "
                            f"which needs {max_in + 1} bits! Because `{dest}` is only `[{w_dest - 1}:0]`, "
                            "the carry-out bit is truncated and the result wraps around to 0."
                        ),
                        how_to_fix=(
                            f"Widen `{dest}` to `[{max_in}:0]` ({max_in + 1} bits) in both the RTL module and testbench, "
                            "or add a dedicated 1-bit `output wire cout`."
                        ),
                    )
                )
                return (dest, w_dest)
        return None

    def _check_undeclared_rtl_signals(
        self,
        rtl_code: str,
        rtl_widths: Dict[str, Tuple[int, str]],
        rtl_modules: List[str],
        findings: List[DebugFinding],
    ) -> None:
        clean = _strip_comments(rtl_code)
        if not clean.strip():
            return

        declared = set(rtl_widths.keys()) | set(rtl_modules)
        for p in _extract_module_ports(rtl_code):
            declared.add(p)
        for m in re.finditer(r"\b(?:parameter|localparam|integer|genvar|logic)\s+(?:\[[^\]]+\]\s*)?([A-Za-z_][A-Za-z0-9_$]*)", clean):
            declared.add(m.group(1))

        # Remove sized or unsized Verilog literals (e.g. 4'b1010, 'd15) and strings before scanning identifiers
        sanitized = re.sub(r"\d*\s*'[bhdoxBHD][0-9a-fA-FxXzZ_]+", " ", clean)
        sanitized = re.sub(r'"[^"]*"', " ", sanitized)
        sanitized = re.sub(r"\$[A-Za-z_][A-Za-z0-9_]*", " ", sanitized)

        reported: set[str] = set()
        for existing in findings:
            if existing.category == "Undeclared Signal":
                m = re.search(r"`([A-Za-z_][A-Za-z0-9_$]*)`", existing.title)
                if m:
                    reported.add(m.group(1))
        for line_idx, line in enumerate(sanitized.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            # Check `assign` statements and assignment expressions inside `always` blocks
            is_expr_line = stripped.startswith("assign ") or (
                ("=" in stripped or "<=" in stripped)
                and not stripped.startswith(("module ", "parameter ", "localparam ", "input ", "output ", "inout ", "wire ", "reg "))
            )
            if not is_expr_line:
                continue
            for ident in re.findall(r"\b([A-Za-z_][A-Za-z0-9_$]*)\b", stripped):
                if ident in _VERILOG_KEYWORDS or ident in declared or ident in reported:
                    continue
                reported.add(ident)
                close = difflib.get_close_matches(ident, sorted(declared), n=1, cutoff=0.6)
                hint = (
                    f"Did you mean `{close[0]}`? Replace `{ident}` with `{close[0]}`, or declare `wire {ident};`."
                    if close
                    else f"Declare `wire {ident};` (or `reg {ident};` if used in an `always` block)."
                )
                findings.append(
                    DebugFinding(
                        category="Undeclared / Implicit Signal",
                        severity="error",
                        line=line_idx,
                        file_label="RTL",
                        title=f"Undeclared signal `{ident}` used in RTL (Line {line_idx})",
                        beginner_explanation=(
                            f"`{ident}` is used on line {line_idx} without being declared as a port, `wire`, or `reg`. "
                            "Verilog silently creates an undriven 1-bit wire (`z`) for undeclared names, causing wrong or `x`/`z` outputs."
                        ),
                        how_to_fix=hint,
                        matched_text=rtl_code.splitlines()[line_idx - 1].strip() if line_idx <= len(rtl_code.splitlines()) else stripped,
                    )
                )

    def _check_rtl_assignment_rules(
        self,
        rtl_code: str,
        rtl_widths: Dict[str, Tuple[int, str]],
        findings: List[DebugFinding],
    ) -> None:
        clean = _strip_comments(rtl_code)
        if not clean.strip():
            return
        existing_cats = {f.category for f in findings}

        # Check `always @(*)` without `else` (latch hazard)
        if re.search(r"\balways\s*@\s*\(\s*\*\s*\)", clean):
            if re.search(r"\bif\s*\(", clean) and not re.search(r"\belse\b", clean):
                findings.append(
                    DebugFinding(
                        category="Combinational Latch Hazard",
                        severity="warning",
                        file_label="RTL",
                        title="Possible unintended latch in `always @(*)` (`if` without `else`)",
                        beginner_explanation=(
                            "In combinational `always @(*)` blocks, if an output is only assigned inside an `if` branch "
                            "and there is no `else` or default assignment, synthesis infers a memory latch."
                        ),
                        how_to_fix="Add an `else` branch or assign a default value at the top of the `always @(*)` block.",
                    )
                )

        # Static reg-vs-wire check when compiler hasn't already flagged it
        if "reg vs wire Mismatch" not in existing_cats and "always" in clean:
            for sig, (_, kind) in rtl_widths.items():
                if "wire" in kind and re.search(rf"\b{re.escape(sig)}\b\s*<?=", clean):
                    # Ensure it's not an `assign sig = ...`
                    if not re.search(rf"\bassign\s+{re.escape(sig)}\b", clean):
                        findings.append(
                            DebugFinding(
                                category="reg vs wire Mismatch",
                                severity="error",
                                file_label="RTL",
                                title=f"Output `{sig}` is declared as `wire` but assigned inside `always`",
                                beginner_explanation=(
                                    f"`{sig}` is driven procedurally inside an `always` block, so it must be declared as `reg` instead of `wire`."
                                ),
                                how_to_fix=f"Change `output wire {sig}` to `output reg {sig}`.",
                            )
                        )
                        break

    def _analyze_simulation_output(self, stdout: str, findings: List[DebugFinding]) -> None:
        if "carry bit truncated" in stdout.lower() or re.search(r"expected\s*=\s*16\s+actual\s*=\s*0", stdout):
            if not any(f.category == "Carry-Width / Overflow Bug" for f in findings):
                findings.append(
                    DebugFinding(
                        category="Carry-Width / Overflow Bug",
                        severity="error",
                        file_label="Design",
                        title="Simulation shows carry-out truncation (15 + 1 -> 0 instead of 16)",
                        beginner_explanation=(
                            "In binary, 15 is `4'b1111` and 1 is `4'b0001`. Their sum is `5'b10000` (16). "
                            "Seeing `actual=0` means the 5th bit (carry) was discarded by a 4-bit destination."
                        ),
                        how_to_fix="Expand the output bus from `[3:0]` to `[4:0]` (5 bits).",
                    )
                )
        if re.search(r"(?:=|\|)\s*[xzXZ]+(?:\s|$|\|)", stdout):
            findings.append(
                DebugFinding(
                    category="Unknown / Floating Signal (X/Z)",
                    severity="warning",
                    file_label="Design",
                    title="Simulation output contains unknown (`x`) or high-impedance (`z`) values",
                    beginner_explanation=(
                        "`x` means an uninitialized `reg` or conflicting drivers; `z` means an undriven/undeclared `wire`."
                    ),
                    how_to_fix="Check reset initialization in your RTL/testbench and verify all signal names match.",
                )
            )
        elif re.search(r"\b(?:FAIL|FAILED|MISMATCH)\b", stdout, re.IGNORECASE):
            if not any(f.severity == "error" for f in findings):
                findings.append(
                    DebugFinding(
                        category="Functional Verification Failure",
                        severity="error",
                        file_label="Design",
                        title="Simulation testbench reported output mismatch (`FAIL`)",
                        beginner_explanation=(
                            "Your RTL compiled without syntax errors, but at least one test case produced a different output than expected."
                        ),
                        how_to_fix="Compare actual vs expected signals in the Simulation logs and Waveform Viewer.",
                    )
                )

    def _build_suggested_rtl(
        self,
        context: DebugContext,
        findings: List[DebugFinding],
        seed_rtl: Optional[str] = None,
    ) -> Optional[str]:
        rtl = seed_rtl or context.rtl_code
        if not rtl.strip():
            return None

        updated = rtl

        # 1. Fix duplicate signal declarations (keep the richer bit-width/signed declaration)
        for finding in findings:
            if finding.file_label == "RTL" and finding.category == "Duplicate Declaration":
                m = re.search(r"`([A-Za-z_][A-Za-z0-9_$]*)`", finding.title)
                if m:
                    dup_sig = m.group(1)
                    decl_re = re.compile(
                        rf"^\s*(?:wire|reg|logic|integer)\b[^;\n]*\b{re.escape(dup_sig)}\b\s*;\s*(?://.*)?$"
                    )
                    lines = updated.splitlines()
                    matching_indices = [idx for idx, ln in enumerate(lines) if decl_re.match(ln)]
                    if len(matching_indices) >= 2:
                        # Score declarations: bit-width `[...]` (+4), `signed` (+2), `reg` (+1), later index tiebreaker
                        def _score(idx: int) -> tuple[int, int]:
                            txt = lines[idx]
                            sc = (4 if "[" in txt else 0) + (2 if "signed" in txt else 0) + (1 if re.search(r"\breg\b", txt) else 0)
                            return (sc, idx)

                        keep_idx = max(matching_indices, key=_score)
                        drop_set = {idx for idx in matching_indices if idx != keep_idx}
                        lines = [ln for idx, ln in enumerate(lines) if idx not in drop_set]
                        updated = "\n".join(lines) + ("\n" if updated.endswith("\n") else "")

        # 2. Fix missing port comma or missing semicolon in RTL
        for finding in findings:
            if finding.file_label == "RTL" and finding.category == "Missing Port Comma" and finding.line:
                updated = _apply_port_comma_fix(updated, finding.line)
            elif finding.file_label == "RTL" and finding.category == "Missing Semicolon / Syntax" and finding.line:
                updated = _apply_semicolon_fix(updated, finding.line)

        # 3. Fix unbalanced begin/end when `begin` > `end`
        for finding in findings:
            if finding.file_label == "RTL" and finding.category == "Unbalanced begin/end":
                clean = _strip_comments(updated)
                b_cnt = len(re.findall(r"\bbegin\b", clean))
                e_cnt = len(re.findall(r"\bend\b", clean))
                if b_cnt > e_cnt and "endmodule" in updated:
                    missing_ends = "\n    end" * (b_cnt - e_cnt)
                    updated = re.sub(r"\bendmodule\b", f"{missing_ends.lstrip()}\nendmodule", updated, count=1)

        # 4. Fix missing endmodule in RTL
        if any(f.file_label == "RTL" and f.category == "Unclosed Module" for f in findings):
            if not re.search(r"\bendmodule\b", _strip_comments(updated)):
                updated = updated.rstrip() + "\nendmodule\n"

        # 5. Fix reg vs wire mismatch (`wire` <-> `reg`)
        for finding in findings:
            if finding.file_label == "RTL" and finding.category == "reg vs wire Mismatch":
                sig_m = re.search(r"for `([A-Za-z_][A-Za-z0-9_$]*)`", finding.title)
                sig_name = sig_m.group(1) if sig_m else None
                if "driven by `assign`" in finding.how_to_fix:
                    if sig_name:
                        updated = re.sub(
                            rf"(\boutput\s+)reg(\b[^;\n]*\b{re.escape(sig_name)}\b)",
                            r"\1wire\2",
                            updated,
                        )
                        updated = re.sub(
                            rf"^(\s*)reg(\b[^;\n]*\b{re.escape(sig_name)}\b)",
                            r"\1wire\2",
                            updated,
                            flags=re.MULTILINE,
                        )
                    else:
                        updated = re.sub(r"\boutput\s+reg\b", "output wire", updated, count=1)
                else:
                    if sig_name:
                        # `output wire ... sig` -> `output reg ... sig`
                        new_u, n1 = re.subn(
                            rf"(\boutput\s+)wire(\b[^;\n]*\b{re.escape(sig_name)}\b)",
                            r"\1reg\2",
                            updated,
                        )
                        if n1 == 0:
                            # `output [3:0] sig` (implicit wire) -> `output reg [3:0] sig`
                            new_u, n2 = re.subn(
                                rf"(\boutput\s+)(?!reg\b|wire\b)([^;\n]*\b{re.escape(sig_name)}\b)",
                                r"\1reg \2",
                                updated,
                            )
                            if n2 == 0:
                                new_u = re.sub(
                                    rf"^(\s*)wire(\b[^;\n]*\b{re.escape(sig_name)}\b)",
                                    r"\1reg\2",
                                    updated,
                                    flags=re.MULTILINE,
                                )
                        updated = new_u
                    elif "always" in updated and re.search(r"\boutput\s+wire\b", updated):
                        updated = re.sub(r"\boutput\s+wire\b", "output reg", updated, count=1)
                    elif "always" in updated and re.search(r"\boutput\s+(?!reg\b)", updated):
                        updated = re.sub(r"\boutput\s+", "output reg ", updated, count=1)

        # 6. Fix undeclared signal typo if close match exists, else insert `wire <sig>;`
        rtl_widths = _parse_signal_widths(updated)
        declared = sorted(set(rtl_widths.keys()) | set(_extract_module_ports(updated)))
        for finding in findings:
            if finding.file_label == "RTL" and finding.category in {"Undeclared / Implicit Signal", "Undeclared Signal"}:
                m = re.search(r"`([A-Za-z_][A-Za-z0-9_$]*)`", finding.title)
                if m:
                    bad_sig = m.group(1)
                    close = difflib.get_close_matches(bad_sig, declared, n=1, cutoff=0.6)
                    if close:
                        updated = re.sub(rf"\b{re.escape(bad_sig)}\b", close[0], updated)
                    else:
                        header_end = re.search(r"\)\s*;\s*\n", updated)
                        if header_end:
                            pos = header_end.end()
                            updated = updated[:pos] + f"    wire {bad_sig};\n" + updated[pos:]

        return updated if updated != context.rtl_code else None

    def _build_suggested_tb(
        self,
        context: DebugContext,
        rtl_modules: List[str],
        findings: List[DebugFinding],
    ) -> Optional[str]:
        tb = context.tb_code
        if not tb.strip() or not rtl_modules:
            return None
        for finding in findings:
            if finding.file_label == "Testbench" and finding.category in {"Incorrect Module Name", "Missing / Misnamed Module"}:
                m = re.search(r"`([A-Za-z_][A-Za-z0-9_$]*)`", finding.title)
                if m:
                    wrong = m.group(1)
                    close = difflib.get_close_matches(wrong, rtl_modules, n=1, cutoff=0.45)
                    if close:
                        return re.sub(rf"\b{re.escape(wrong)}\b", close[0], tb, count=1)
        return None


class DebugAssistant:
    """Facade coordinating the active debug backend (rule-based in v1, AI-ready for v2)."""

    def __init__(self, backend: Optional[BaseDebugBackend] = None) -> None:
        self.backend: BaseDebugBackend = backend or RuleBasedDebugBackend()

    def set_backend(self, backend: BaseDebugBackend) -> None:
        self.backend = backend

    def analyze(self, context: DebugContext) -> DebugReport:
        return self.backend.analyze(context)
