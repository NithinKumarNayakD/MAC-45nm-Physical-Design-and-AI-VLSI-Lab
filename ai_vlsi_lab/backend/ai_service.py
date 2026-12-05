"""Real LLM AI Debugging Service for AI VLSI LAB.

Strict honesty & security guarantees:
- Uses ONLY real LLM APIs (Google Gemini, OpenAI, or local Ollama).
- NEVER returns hardcoded/mock/simulated AI responses.
- NEVER exposes API keys to the frontend.
- If unconfigured or an API error occurs, reports `NOT_CONFIGURED` or `FAILED` truthfully.
"""

from __future__ import annotations

import difflib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from src.xdc_manager import extract_module_names, extract_rtl_ports

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"
AI_CONFIG_FILE = Path(__file__).resolve().parent / "ai_config.json"


def _read_dotenv() -> Dict[str, str]:
    """Parse `.env` file without requiring third-party dependencies."""
    values: Dict[str, str] = {}
    if not ENV_FILE.is_file():
        return values
    for raw_line in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def load_ai_settings() -> Dict[str, Any]:
    """Load AI configuration with strict priority:
    1. Backend OS environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `AI_PROVIDER`)
    2. Project `.env` file
    3. Saved `backend/ai_config.json` (only fills missing values or overrides when env has no key)
    """
    dotenv = _read_dotenv()

    env_provider = (os.environ.get("AI_PROVIDER") or dotenv.get("AI_PROVIDER") or "").strip().lower()
    env_model = (os.environ.get("AI_MODEL") or dotenv.get("AI_MODEL") or "").strip()
    env_gemini = (os.environ.get("GEMINI_API_KEY") or dotenv.get("GEMINI_API_KEY") or "").strip()
    env_openai = (os.environ.get("OPENAI_API_KEY") or dotenv.get("OPENAI_API_KEY") or "").strip()
    env_ollama = (os.environ.get("OLLAMA_URL") or dotenv.get("OLLAMA_URL") or "").strip()

    cfg: Dict[str, Any] = {
        "provider": env_provider,
        "model_name": env_model or "gemini-2.5-flash",
        "gemini_api_key": env_gemini,
        "openai_api_key": env_openai,
        "ollama_url": env_ollama or "http://127.0.0.1:11434",
        "source": (
            "environment"
            if (os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY") or os.environ.get("AI_PROVIDER") == "ollama")
            else (".env" if (dotenv.get("GEMINI_API_KEY") or dotenv.get("OPENAI_API_KEY") or dotenv.get("AI_PROVIDER") == "ollama") else "none")
        ),
    }

    if AI_CONFIG_FILE.is_file():
        try:
            saved = json.loads(AI_CONFIG_FILE.read_text(encoding="utf-8"))
            saved_prov = str(saved.get("provider") or "").strip().lower()
            saved_key = str(saved.get("api_key") or "").strip()
            saved_model = str(saved.get("model_name") or "").strip()
            saved_ollama = str(saved.get("ollama_url") or "").strip()

            # Environment/.env keys take priority unless no env key is set and ai_config.json provides one
            if not (env_gemini or env_openai):
                if saved_prov:
                    cfg["provider"] = saved_prov
                if saved_model:
                    cfg["model_name"] = saved_model
                if saved_ollama:
                    cfg["ollama_url"] = saved_ollama
                if saved_key:
                    target_prov = cfg["provider"] or "gemini"
                    if target_prov == "openai":
                        cfg["openai_api_key"] = saved_key
                    else:
                        cfg["gemini_api_key"] = saved_key
                    cfg["source"] = "saved_config"
                elif saved_prov == "ollama":
                    cfg["source"] = "saved_config"
        except (OSError, json.JSONDecodeError):
            pass

    # Infer provider automatically whenever an API key is present
    if not cfg["provider"] or cfg["provider"] == "unconfigured":
        if cfg["gemini_api_key"]:
            cfg["provider"] = "gemini"
        elif cfg["openai_api_key"]:
            cfg["provider"] = "openai"
        else:
            cfg["provider"] = "unconfigured"

    return cfg


def save_ai_settings(
    provider: str,
    model_name: str,
    api_key: Optional[str] = None,
    ollama_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist AI settings locally in `backend/ai_config.json` (never sent back to frontend)."""
    existing = {}
    if AI_CONFIG_FILE.is_file():
        try:
            existing = json.loads(AI_CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}

    clean_prov = (provider or "unconfigured").strip().lower()
    cleaned_key = api_key.strip() if api_key is not None else ""
    if cleaned_key.lower().startswith(("http://", "https://")):
        raise ValueError(
            "You pasted a website URL into the API Key field. Open that URL in your browser, create an API key "
            "(e.g. starting with `AIza...` for Gemini or `sk-...` for OpenAI), and paste only the key."
        )

    payload = {
        "provider": clean_prov,
        "model_name": (model_name or "gemini-2.5-flash").strip(),
        "ollama_url": (ollama_url or existing.get("ollama_url") or "http://127.0.0.1:11434").strip(),
        "api_key": cleaned_key if cleaned_key != "" else existing.get("api_key", ""),
    }
    AI_CONFIG_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return get_public_ai_status()


def get_public_ai_status() -> Dict[str, Any]:
    """Return safe, key-redacted AI configuration status for the frontend."""
    cfg = load_ai_settings()
    prov = cfg["provider"]
    has_key = False
    if prov == "gemini":
        has_key = bool(cfg["gemini_api_key"])
    elif prov == "openai":
        has_key = bool(cfg["openai_api_key"])
    elif prov == "ollama":
        has_key = bool(cfg["ollama_url"])

    configured = prov in {"gemini", "openai", "ollama"} and has_key
    return {
        "configured": configured,
        "connected": configured,
        "status_label": "Connected" if configured else "Disconnected",
        "provider": prov,
        "model_name": cfg["model_name"],
        "ollama_url": cfg["ollama_url"],
        "has_api_key": has_key,
        "source": cfg.get("source", "none"),
        "message": (
            f"AI Agent Connected ({prov} · {cfg['model_name']})"
            if configured
            else "AI Agent Disconnected"
        ),
    }


def test_ai_connection() -> Dict[str, Any]:
    """Perform a live lightweight API request to verify configured AI provider connectivity."""
    import time

    cfg = load_ai_settings()
    prov = cfg["provider"]
    model_name = cfg["model_name"]
    if prov == "unconfigured" or (prov == "gemini" and not cfg["gemini_api_key"]) or (prov == "openai" and not cfg["openai_api_key"]):
        return {
            "ok": False,
            "connected": False,
            "provider": prov,
            "model_name": model_name,
            "latency_ms": 0.0,
            "message": f"No active API key configured for provider `{prov}`.",
        }

    start = time.perf_counter()
    try:
        if prov == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            payload = {"contents": [{"parts": [{"text": "Reply with OK"}]}]}
            with httpx.Client(timeout=20.0) as client:
                r = client.post(url, headers={"x-goog-api-key": cfg["gemini_api_key"]}, json=payload)
                r.raise_for_status()
        elif prov == "openai":
            url = "https://api.openai.com/v1/chat/completions"
            payload = {"model": model_name, "messages": [{"role": "user", "content": "Reply with OK"}], "max_tokens": 5}
            with httpx.Client(timeout=20.0) as client:
                r = client.post(url, headers={"Authorization": f"Bearer {cfg['openai_api_key']}"}, json=payload)
                r.raise_for_status()
        elif prov == "ollama":
            url = f"{cfg['ollama_url'].rstrip('/')}/api/tags"
            with httpx.Client(timeout=10.0) as client:
                r = client.get(url)
                r.raise_for_status()
                models = [m.get("name", "") for m in r.json().get("models", [])]
                if models and not any(model_name == m or m.startswith(model_name + ":") or model_name in m for m in models):
                    return {
                        "ok": False,
                        "connected": True,
                        "provider": prov,
                        "model_name": model_name,
                        "latency_ms": round((time.perf_counter() - start) * 1000.0, 1),
                        "message": f"Ollama is running, but model `{model_name}` is not pulled yet (found: {', '.join(models)}).",
                    }
        latency = round((time.perf_counter() - start) * 1000.0, 1)
        return {
            "ok": True,
            "connected": True,
            "provider": prov,
            "model_name": model_name,
            "latency_ms": latency,
            "message": f"Verified live connection to {prov} ({model_name}) in {latency} ms.",
        }
    except Exception as exc:
        msg = str(exc)
        for secret in (cfg.get("gemini_api_key", ""), cfg.get("openai_api_key", "")):
            if secret:
                msg = msg.replace(secret, "***REDACTED***")
        return {
            "ok": False,
            "connected": False,
            "provider": prov,
            "model_name": model_name,
            "latency_ms": round((time.perf_counter() - start) * 1000.0, 1),
            "message": f"Connection test failed ({prov}): {msg}",
        }


@dataclass
class AIDebugInput:
    """All 7 required engineering context inputs sent to the real LLM."""

    rtl_code: str
    rtl_filename: str
    compiler_errors: str
    tb_code: str
    tb_filename: str
    simulation_output: str
    expected_output: str
    module_interface: str
    design_requirements: str


@dataclass
class AIDebugResult:
    """Structured real AI diagnosis response (or honest NOT_CONFIGURED / FAILED status)."""

    status: str  # COMPLETED | NOT_CONFIGURED | FAILED
    provider: str
    model_name: str
    error_message: str = ""
    root_cause: str = ""
    relevant_lines: List[int] = field(default_factory=list)
    simple_explanation: str = ""
    suggested_fix_summary: str = ""
    corrected_rtl: Optional[str] = None
    corrected_tb: Optional[str] = None
    why_it_works: str = ""
    possible_side_effects: str = ""
    changed_lines: List[Dict[str, Any]] = field(default_factory=list)
    unified_diff: str = ""


def format_module_interface(rtl_code: str) -> str:
    mods = extract_module_names(rtl_code)
    if not mods:
        return "No valid module header parsed."
    top = mods[0]
    ports = extract_rtl_ports(rtl_code, top_module=top)
    port_strs = [f"{p.direction} [{p.msb}:{p.lsb}] {p.name}" if p.width > 1 else f"{p.direction} {p.name}" for p in ports]
    return f"Module `{top}` ports: " + (", ".join(port_strs) if port_strs else "None")


def extract_expected_output_hint(tb_code: str, sim_stdout: str) -> str:
    """Extract expected output lines from simulation failure logs or testbench comments."""
    lines: List[str] = []
    for ln in (sim_stdout or "").splitlines():
        if re.search(r"\b(?:expected|FAIL|MISMATCH)\b", ln, re.IGNORECASE):
            lines.append(ln.strip())
    if lines:
        return "\n".join(lines[:20])
    tb_hints = [ln.strip() for ln in (tb_code or "").splitlines() if "expected" in ln.lower() or "PASS" in ln]
    return "\n".join(tb_hints[:15]) if tb_hints else "Verify all testbench assertions pass (`VERIFICATION: PASS`)."


def compute_code_diff(original_code: str, corrected_code: str, filename: str = "design.v") -> tuple[str, List[Dict[str, Any]]]:
    """Compute unified diff and structured changed-line records."""
    orig_lines = original_code.splitlines()
    corr_lines = corrected_code.splitlines()
    udiff = "\n".join(
        difflib.unified_diff(
            orig_lines,
            corr_lines,
            fromfile=f"original/{filename}",
            tofile=f"corrected/{filename}",
            lineterm="",
        )
    )
    sm = difflib.SequenceMatcher(None, orig_lines, corr_lines)
    changes: List[Dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        changes.append(
            {
                "type": tag,
                "original_start": i1 + 1,
                "original_end": i2,
                "corrected_start": j1 + 1,
                "corrected_end": j2,
                "removed": orig_lines[i1:i2],
                "added": corr_lines[j1:j2],
            }
        )
    return udiff, changes


def build_llm_debug_prompt(inp: AIDebugInput) -> str:
    """Construct the strict engineering prompt with all 7 required context inputs."""
    numbered_rtl = "\n".join(f"{idx:4d}: {ln}" for idx, ln in enumerate(inp.rtl_code.splitlines(), start=1))
    return (
        "You are a senior VLSI RTL Verification & Debugging Engineer.\n"
        "Analyze the Verilog RTL bug(s) strictly from the provided files and real tool outputs.\n"
        "Preserve the user's original design intent and avoid unnecessary edits to unrelated code.\n"
        "Return ONLY valid JSON with this exact schema:\n"
        "{\n"
        '  "root_cause": "concise technical root cause",\n'
        '  "relevant_lines": [1, 2],\n'
        '  "simple_explanation": "beginner-friendly explanation in plain English",\n'
        '  "suggested_fix_summary": "short summary of what changed",\n'
        '  "corrected_rtl": "COMPLETE corrected Verilog RTL file content",\n'
        '  "corrected_tb": "COMPLETE updated testbench ONLY if port widths changed and TB must match, else null",\n'
        '  "why_it_works": "explanation of why the fix resolves the syntax or functional bug",\n'
        '  "possible_side_effects": "any downstream port/testbench/hardware side effects to watch for"\n'
        "}\n\n"
        f"1. MODULE INTERFACE:\n{inp.module_interface}\n\n"
        f"2. USER DESIGN REQUIREMENTS:\n{inp.design_requirements or 'Not specified — preserve existing module functionality and make all testbench checks pass.'}\n\n"
        f"3. ORIGINAL RTL ({inp.rtl_filename}, line-numbered):\n```verilog\n{numbered_rtl}\n```\n\n"
        f"4. COMPILER ERRORS (iverilog):\n```text\n{inp.compiler_errors or '(None — compiled cleanly)'}\n```\n\n"
        f"5. TESTBENCH CODE ({inp.tb_filename}):\n```verilog\n{inp.tb_code or '(None provided)'}\n```\n\n"
        f"6. ACTUAL SIMULATION OUTPUT (vvp):\n```text\n{inp.simulation_output or '(Not simulated / compilation failed)'}\n```\n\n"
        f"7. EXPECTED OUTPUT:\n```text\n{inp.expected_output}\n```\n"
    )


def _repair_json_candidate(raw: str) -> str:
    """Repair common LLM JSON formatting issues (raw newlines, trailing commas, unescaped quotes inside code strings)."""
    # 1. Strip control characters except tab/newline
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw)

    # 2. Convert `"key": """..."""` or `"key": ```verilog...``` or backtick blocks into valid JSON strings
    def _encode_block(m: re.Match) -> str:
        return m.group(1) + json.dumps(m.group(2))

    s = re.sub(r'(:\s*)"""([\s\S]*?)"""', _encode_block, s)
    s = re.sub(r'(:\s*)```(?:verilog|systemverilog|sv|tcl)?\s*\n([\s\S]*?)```', _encode_block, s, flags=re.IGNORECASE)
    s = re.sub(r"(:\s*)`([^`]+)`", _encode_block, s)

    # 3. Collapse Python/JS string concatenation `"part1" + "part2"` across lines
    s = re.sub(r'"\s*\+\s*\n?\s*"', "", s)

    # 4. Remove trailing commas before } or ]
    s = re.sub(r",(\s*[}\]])", r"\1", s)

    # 5. Walk string literals carefully: only treat unescaped `"` as closing the string
    # if it is followed by `:` (JSON key), `}`/`]`, or `,` followed by `"<next_key>":` or `}`/`]`!
    out: List[str] = []
    in_str = False
    escaped = False
    n = len(s)
    i = 0
    while i < n:
        ch = s[i]
        if in_str:
            if escaped:
                out.append(ch)
                escaped = False
            elif ch == "\\":
                out.append(ch)
                escaped = True
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                pass
            elif ch == "\t":
                out.append("\\t")
            elif ch == '"':
                rest = s[i + 1 :]
                is_json_end = bool(
                    re.match(r'^\s*(?::|}|\]|,\s*(?:"[A-Za-z0-9_.-]+"\s*:|}|\]|$)|$)', rest)
                )
                if is_json_end:
                    in_str = False
                    out.append('"')
                else:
                    out.append('\\"')
            else:
                out.append(ch)
        else:
            if ch == '"':
                in_str = True
            out.append(ch)
        i += 1
    return "".join(out)


def _extract_json_from_llm_text(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    candidates = [cleaned]
    first = cleaned.find("{")
    last = cleaned.rfind("}")
    if first != -1 and last > first:
        candidates.append(cleaned[first : last + 1])

    def _merge_external_fenced_code(obj: Dict[str, Any]) -> Dict[str, Any]:
        code_blks = re.findall(r"```(?:verilog|systemverilog|sv)?\s*\n([\s\S]*?)```", text, re.IGNORECASE)
        if not code_blks:
            return obj
        # Preserve explicit JSON code fields if already populated; otherwise bind fenced code blocks
        best_code = max(code_blks, key=len).strip()
        if best_code and ("tb_filename" in obj or "sim_top_module" in obj) and not str(obj.get("tb_code") or "").strip():
            obj["tb_code"] = best_code
        elif best_code and "rtl_filename" in obj and not str(obj.get("rtl_code") or "").strip():
            obj["rtl_code"] = best_code
        elif best_code and "bug_location" in obj and not obj.get("rtl_updates") and not obj.get("tb_update"):
            if str(obj.get("bug_location", "")).lower() == "testbench":
                obj["tb_update"] = best_code
            elif "rtl_target_file" in obj:
                obj["rtl_updates"] = {str(obj["rtl_target_file"]): best_code}
        return obj

    last_exc: Optional[Exception] = None
    for cand in candidates:
        for attempt_txt in (cand, _repair_json_candidate(cand)):
            try:
                parsed = json.loads(attempt_txt, strict=False)
                if isinstance(parsed, dict):
                    return _merge_external_fenced_code(parsed)
            except json.JSONDecodeError as exc:
                last_exc = exc

    # Fallback: if small local model emitted Markdown ```verilog blocks or unquoted code alongside metadata
    tb_blk = re.search(r"```(?:verilog|systemverilog|sv)?\s*\n([\s\S]*?\bendmodule\b[\s\S]*?)```", text, re.IGNORECASE)
    if tb_blk and ("tb_code" in text or "rtl_code" in text or "endmodule" in tb_blk.group(1)):
        recovered: Dict[str, Any] = {}
        for k in ("tb_filename", "sim_top_module", "top_module", "rtl_filename", "summary", "status", "bug_location", "root_cause"):
            km = re.search(rf'"{k}"\s*:\s*"([^"\n]+)"', text)
            if km:
                recovered[k] = km.group(1).strip()
        code_txt = tb_blk.group(1).strip()
        if "tb_code" in text or "sim_top_module" in recovered or "tb_filename" in recovered:
            recovered["tb_code"] = code_txt
        elif "rtl_code" in text:
            recovered["rtl_code"] = code_txt
        if recovered:
            return recovered

    if last_exc:
        raise last_exc
    raise json.JSONDecodeError("Empty or non-object JSON response from LLM", cleaned, 0)


class RealLLMDebugService:
    """Real LLM API debugging service — zero mock or hardcoded fallback."""

    def analyze(self, inp: AIDebugInput) -> AIDebugResult:
        cfg = load_ai_settings()
        provider = cfg["provider"]
        model_name = cfg["model_name"]

        if provider == "unconfigured":
            return AIDebugResult(
                status="NOT_CONFIGURED",
                provider=provider,
                model_name=model_name,
                error_message="AI Agent Disconnected — enter an API key or Ollama endpoint to analyze RTL.",
            )

        if provider == "gemini" and not cfg["gemini_api_key"]:
            return AIDebugResult(
                status="NOT_CONFIGURED",
                provider=provider,
                model_name=model_name,
                error_message="AI_PROVIDER is `gemini` but `GEMINI_API_KEY` is missing in `.env` or Settings.",
            )

        if provider == "openai" and not cfg["openai_api_key"]:
            return AIDebugResult(
                status="NOT_CONFIGURED",
                provider=provider,
                model_name=model_name,
                error_message="AI_PROVIDER is `openai` but `OPENAI_API_KEY` is missing in `.env` or Settings.",
            )

        prompt = build_llm_debug_prompt(inp)

        try:
            raw_data = self._call_provider(provider, model_name, cfg, prompt)
        except Exception as exc:
            msg = str(exc)
            for secret in (cfg.get("gemini_api_key", ""), cfg.get("openai_api_key", "")):
                if secret:
                    msg = msg.replace(secret, "***REDACTED***")
            return AIDebugResult(
                status="FAILED",
                provider=provider,
                model_name=model_name,
                error_message=f"Real AI API call failed ({provider}): {msg}",
            )

        corrected_rtl = raw_data.get("corrected_rtl")
        if not isinstance(corrected_rtl, str) or not corrected_rtl.strip():
            return AIDebugResult(
                status="FAILED",
                provider=provider,
                model_name=model_name,
                error_message="AI provider responded without a valid `corrected_rtl` string.",
            )

        corrected_tb = raw_data.get("corrected_tb")
        if not isinstance(corrected_tb, str) or not corrected_tb.strip() or corrected_tb.strip() == inp.tb_code.strip():
            corrected_tb = None

        rel_lines = [int(x) for x in raw_data.get("relevant_lines", []) if isinstance(x, int)]
        udiff, changes = compute_code_diff(inp.rtl_code, corrected_rtl, inp.rtl_filename)

        return AIDebugResult(
            status="COMPLETED",
            provider=provider,
            model_name=model_name,
            root_cause=str(raw_data.get("root_cause", "")),
            relevant_lines=rel_lines,
            simple_explanation=str(raw_data.get("simple_explanation", "")),
            suggested_fix_summary=str(raw_data.get("suggested_fix_summary", "")),
            corrected_rtl=corrected_rtl,
            corrected_tb=corrected_tb,
            why_it_works=str(raw_data.get("why_it_works", "")),
            possible_side_effects=str(raw_data.get("possible_side_effects", "")),
            changed_lines=changes,
            unified_diff=udiff,
        )

    def _call_provider(self, provider: str, model_name: str, cfg: Dict[str, Any], prompt: str) -> Dict[str, Any]:
        if provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
            }
            with httpx.Client(timeout=45.0) as client:
                r = client.post(url, headers={"x-goog-api-key": cfg["gemini_api_key"]}, json=payload)
                r.raise_for_status()
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                return _extract_json_from_llm_text(text)

        if provider == "openai":
            url = "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": model_name,
                "response_format": {"type": "json_object"},
                "temperature": 0.1,
                "messages": [{"role": "user", "content": prompt}],
            }
            with httpx.Client(timeout=45.0) as client:
                r = client.post(url, headers={"Authorization": f"Bearer {cfg['openai_api_key']}"}, json=payload)
                r.raise_for_status()
                text = r.json()["choices"][0]["message"]["content"]
                return _extract_json_from_llm_text(text)

        if provider == "ollama":
            url = f"{cfg['ollama_url'].rstrip('/')}/api/chat"
            payload = {
                "model": model_name,
                "stream": False,
                "keep_alive": "15m",
                "options": {"temperature": 0.1, "num_predict": 1600, "num_ctx": 8192},
                "messages": [{"role": "user", "content": prompt}],
            }
            with httpx.Client(timeout=90.0) as client:
                r = client.post(url, json=payload)
                r.raise_for_status()
                text = r.json()["message"]["content"]
                return _extract_json_from_llm_text(text)

        raise ValueError(f"Unsupported AI_PROVIDER `{provider}`")
