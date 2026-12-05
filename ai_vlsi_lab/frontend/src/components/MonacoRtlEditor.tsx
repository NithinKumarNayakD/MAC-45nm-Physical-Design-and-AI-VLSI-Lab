import React, { useEffect, useRef } from "react";
import Editor, { loader, type OnMount } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import type { CompilerMarker } from "../types";

// Configure Monaco to load strictly from local npm bundle (works offline, no CDN dependency)
loader.config({ monaco });

let verilogRegistered = false;
function ensureVerilogLanguage() {
  if (verilogRegistered) return;
  verilogRegistered = true;

  monaco.languages.register({ id: "verilog" });
  monaco.languages.setMonarchTokensProvider("verilog", {
    keywords: [
      "module", "endmodule", "input", "output", "inout", "wire", "reg", "logic",
      "assign", "always", "initial", "begin", "end", "if", "else", "case", "endcase",
      "default", "for", "while", "posedge", "negedge", "integer", "parameter",
      "localparam", "task", "endtask", "function", "endfunction", "generate", "endgenerate",
      "signed", "unsigned", "genvar",
    ],
    tokenizer: {
      root: [
        [/\/\/.*$/, "comment"],
        [/\/\*/, "comment", "@comment"],
        [/`[a-zA-Z_]\w*/, "keyword.directive"],
        [/\$[a-zA-Z_]\w*/, "predefined"],
        [/\d*\s*'[bhdoxBHD][0-9a-fA-FxXzZ_]+/, "number"],
        [/\b\d+\b/, "number"],
        [/"([^"\\]|\\.)*"/, "string"],
        [
          /[a-zA-Z_][\w$]*/,
          {
            cases: {
              "@keywords": "keyword",
              "@default": "identifier",
            },
          },
        ],
        [/[{}()\[\]]/, "@brackets"],
        [/<=|>=|===|!==|==|!=|&&|\|\||[+\-*\/%&|^~<>?:=]/, "operator"],
      ],
      comment: [
        [/[^/*]+/, "comment"],
        [/\*\//, "comment", "@pop"],
        [/[/*]/, "comment"],
      ],
    },
  });

  monaco.editor.defineTheme("vlsi-dark", {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "keyword", foreground: "38BDF8", fontStyle: "bold" },
      { token: "keyword.directive", foreground: "F59E0B" },
      { token: "predefined", foreground: "FBBF24" },
      { token: "number", foreground: "C084FC" },
      { token: "string", foreground: "34D399" },
      { token: "comment", foreground: "64748B", fontStyle: "italic" },
    ],
    colors: {
      "editor.background": "#090d16",
      "editor.lineHighlightBackground": "#11192b",
      "editorLineNumber.foreground": "#475569",
      "editorLineNumber.activeForeground": "#38BDF8",
    },
  });
}

export function formatVerilogText(src: string): string {
  const lines = (src || "").replace(/\r\n/g, "\n").split("\n");
  let indent = 0;
  const out: string[] = [];
  for (const raw of lines) {
    const trimmed = raw.trim();
    if (!trimmed) {
      out.push("");
      continue;
    }
    if (/^(?:end|endcase|endtask|endfunction|endgenerate|endmodule|\);)/.test(trimmed)) {
      indent = Math.max(0, indent - 1);
    }
    out.push("    ".repeat(indent) + trimmed);
    if (
      /\b(?:begin|case|task|function|generate)\b/.test(trimmed) &&
      !/\bend\b/.test(trimmed)
    ) {
      indent += 1;
    } else if (/^module\b/.test(trimmed) && /\(\s*$/.test(trimmed)) {
      indent += 1;
    }
  }
  return out.join("\n");
}

interface MonacoRtlEditorProps {
  value: string;
  onChange: (val: string) => void;
  markers?: CompilerMarker[];
  height?: string;
  readOnly?: boolean;
  title?: string;
  filename?: string;
}

export const MonacoRtlEditor: React.FC<MonacoRtlEditorProps> = ({
  value,
  onChange,
  markers = [],
  height = "380px",
  readOnly = false,
  title,
}) => {
  ensureVerilogLanguage();
  const editorRef = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);

  const handleMount: OnMount = (editor) => {
    editorRef.current = editor;
  };

  useEffect(() => {
    const editor = editorRef.current;
    if (!editor) return;
    const model = editor.getModel();
    if (!model) return;

    const lineCount = model.getLineCount();
    const monacoMarkers: monaco.editor.IMarkerData[] = markers.map((m) => {
      const safeLine = Math.min(Math.max(1, m.line), lineCount);
      return {
        severity: m.severity === "warning" ? monaco.MarkerSeverity.Warning : monaco.MarkerSeverity.Error,
        message: m.message,
        startLineNumber: safeLine,
        endLineNumber: safeLine,
        startColumn: 1,
        endColumn: model.getLineMaxColumn(safeLine),
      };
    });
    monaco.editor.setModelMarkers(model, "iverilog", monacoMarkers);
  }, [markers, value]);

  return (
    <div className="rounded-lg border border-[#1f2c42] bg-[#090d16] overflow-hidden">
      {title && (
        <div className="px-3 py-1.5 bg-[#0f1623] border-b border-[#1f2c42] text-xs font-mono text-slate-300 flex items-center justify-between">
          <span>{title}</span>
          <span className="text-slate-500">{(value || "").split("\n").length} lines</span>
        </div>
      )}
      <Editor
        height={height}
        language="verilog"
        theme="vlsi-dark"
        value={value}
        onChange={(v) => onChange(v ?? "")}
        onMount={handleMount}
        options={{
          readOnly,
          minimap: { enabled: false },
          fontSize: 13,
          lineNumbers: "on",
          scrollBeyondLastLine: false,
          automaticLayout: true,
          tabSize: 4,
          renderLineHighlight: "all",
          fontFamily: "'JetBrains Mono', Consolas, monospace",
        }}
      />
    </div>
  );
};
