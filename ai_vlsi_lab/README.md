# AI VLSI LAB — Universal AI RTL Debugger

**AI VLSI LAB — Universal AI RTL Debugger** is a full-stack autonomous RTL verification, debugging, and FPGA engineering platform powered by **ONE central intelligent AI agent** (`backend/ai_agent.py`, `UniversalVlsiAgent`), integrated directly with a **4-pane Monaco RTL IDE**, real **Icarus Verilog (`iverilog` / `vvp`)**, and optional **Xilinx Vivado** synthesis/implementation/GUI execution.

*(The original standalone Streamlit interface [`app.py`](app.py) is preserved alongside the full-stack IDE.)*

---

## Architecture Highlights

1. **Single Central AI VLSI Agent (`backend/ai_agent.py`)**:
   - **One unified AI agent** handles RTL comprehension, syntax/compiler debugging, functional mismatch reasoning, width/signedness/FSM/reset analysis, testbench generation, working-copy repair, verification retries (configurable retry limit, default `5`), conversational Q&A, and post-verification Vivado guidance.
   - Connects exclusively to your configured real LLM API (**Google Gemini**, **OpenAI**, or **local Ollama**) via `.env` / Settings — zero multiple competing agents, zero hardcoded responses, zero fake AI fallbacks.
   - Real-time status transitions tied directly to backend tool steps: `Reading RTL` -> `Understanding design` -> `Compiling RTL` -> `Analyzing compiler errors` -> `Running simulation` -> `Analyzing functional mismatch` -> `Generating correction` -> `Applying correction` -> `Recompiling` -> `Re-running simulation` -> `Verifying` -> `Verified` / `Failed` / `Needs User Input`.
2. **4-Pane Universal RTL Debugging IDE (`frontend/src/pages/RtlEditorView.tsx`)**:
   - **Left Pane**: Multi-file project explorer (upload/create multiple `.v` RTL modules + testbench), dynamic **Top Module** selector, **Design Description / Specs**, and **Expected Outputs**.
   - **Center Pane**: Monaco Verilog editor with syntax highlighting, line numbers, compiler error markers, code formatting, debounced initial compilation, **`DEBUG WITH AI`**, **`Auto Debug & Verify`** (autonomous mode), and **`Run Verification`**.
   - **Right Pane**: Single Central AI Agent panel showing live agent phase, objective verification card (`Compilation: PASS/FAIL`, `Simulation: PASS/FAIL`, `Passed`, `Failed`, `Verification: VERIFIED / FAILED / INCOMPLETE`), root-cause explanation, **`Apply AI Fix`**, **`Accept All Fixes`**, **`Reject Fix`**, **`Undo`**, **`Compare Changes`**, and interactive chat.
   - **Bottom Pane**: `Compiler Terminal`, `Simulation Output`, `Test Results & Diff` (`DiffViewer`), `Waveforms` (`WaveformViewer`), and `Tool Log & History` (`code_versions` backups + agent tool calls).
3. **Controlled EDA Tool Layer (`agent/`, `workspaces/project_<id>/`)**:
   - Isolates each project workspace and working copy (`working_copy/`), validates filenames and paths, enforces compile/simulation timeouts, and executes real `iverilog` + `vvp` (and Vivado Tcl when requested).

---

## Setup & Launch on Windows

1. Copy `.env.example` to `.env` and add your real LLM key (or configure it in **Settings** inside the UI):
   ```env
   AI_PROVIDER=gemini
   AI_MODEL=gemini-2.5-flash
   GEMINI_API_KEY=your_real_gemini_api_key_here
   ```
   *(Never paste a website URL into the API Key box; generate a key at `https://aistudio.google.com/apikey` or use `openai` / local `ollama`.)*
2. Install/build frontend (if modified):
   ```powershell
   npm.cmd --prefix frontend install
   npm.cmd --prefix frontend run build
   ```
3. Launch all services using **`launch_ai_vlsi_lab.bat`**, then open **`http://127.0.0.1:5173`** (or **`http://127.0.0.1:8000`** for the built production UI).

---

## Testing & Limitations

Run all 47 tests covering syntax repair, multi-module functional bugs, autonomous retry limits, honest unfixable/needs-input reporting, `iverilog`/`vvp` isolation, VCD capture, Vivado Tcl generation, and API key protection:

```powershell
python -m pytest -v
```

- **External API Credentials Required for Live LLM Reasoning**: Without a configured Gemini/OpenAI API key or running Ollama server, live LLM diagnosis truthfully reports unconfigured status rather than fabricating responses.
- **Physical FPGA Programming**: Requires a Xilinx FPGA target board attached via JTAG.
