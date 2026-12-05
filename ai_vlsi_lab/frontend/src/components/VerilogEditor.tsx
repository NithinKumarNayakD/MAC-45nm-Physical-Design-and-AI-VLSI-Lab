import React, { useMemo, useRef } from "react";

interface VerilogEditorProps {
  value: string;
  onChange?: (val: string) => void;
  readOnly?: boolean;
  height?: string;
  title?: string;
}

const KEYWORDS = new Set([
  "module", "endmodule", "input", "output", "inout", "wire", "reg", "logic",
  "assign", "always", "initial", "begin", "end", "if", "else", "case", "endcase",
  "default", "for", "while", "posedge", "negedge", "integer", "parameter",
  "localparam", "task", "endtask", "function", "endfunction", "generate", "endgenerate",
]);

function escapeHtml(raw: string): string {
  return raw.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function highlightVerilogLine(line: string): string {
  const commentIdx = line.indexOf("//");
  const codePart = commentIdx >= 0 ? line.slice(0, commentIdx) : line;
  const commentPart = commentIdx >= 0 ? line.slice(commentIdx) : "";

  const tokenized = escapeHtml(codePart).replace(
    /(`timescale|`define|`include|\$[A-Za-z_][A-Za-z0-9_]*|\b\d+'[bhdoxBHD][0-9a-fA-FxXzZ_]+\b|\b\d+\b|"[^"]*"|\b[A-Za-z_][A-Za-z0-9_$]*\b)/g,
    (match) => {
      if (match.startsWith("`") || match.startsWith("$")) {
        return `<span class="text-amber-300">${match}</span>`;
      }
      if (match.startsWith('"')) {
        return `<span class="text-emerald-300">${match}</span>`;
      }
      if (/^\d/.test(match)) {
        return `<span class="text-purple-300">${match}</span>`;
      }
      if (KEYWORDS.has(match)) {
        return `<span class="text-sky-400 font-semibold">${match}</span>`;
      }
      return match;
    }
  );

  const commentHtml = commentPart
    ? `<span class="text-slate-500 italic">${escapeHtml(commentPart)}</span>`
    : "";

  return (tokenized + commentHtml) || "&nbsp;";
}

export const VerilogEditor: React.FC<VerilogEditorProps> = ({
  value,
  onChange,
  readOnly = false,
  height = "380px",
  title,
}) => {
  const preRef = useRef<HTMLPreElement>(null);
  const gutterRef = useRef<HTMLDivElement>(null);

  const lines = useMemo(() => (value || "").split("\n"), [value]);
  const highlightedHtml = useMemo(
    () => lines.map((ln) => highlightVerilogLine(ln)).join("\n"),
    [lines]
  );

  const handleScroll = (e: React.UIEvent<HTMLTextAreaElement>) => {
    const target = e.currentTarget;
    if (preRef.current) {
      preRef.current.scrollTop = target.scrollTop;
      preRef.current.scrollLeft = target.scrollLeft;
    }
    if (gutterRef.current) {
      gutterRef.current.scrollTop = target.scrollTop;
    }
  };

  return (
    <div className="rounded-lg border border-[#1f2c42] bg-[#0a0f1a] overflow-hidden flex flex-col">
      {title && (
        <div className="px-3 py-1.5 bg-[#0f1623] border-b border-[#1f2c42] text-xs font-mono text-slate-300 flex items-center justify-between">
          <span>{title}</span>
          <span className="text-slate-500">{lines.length} lines</span>
        </div>
      )}
      <div className="relative flex font-mono text-[13px] leading-[1.55]" style={{ height }}>
        <div
          ref={gutterRef}
          className="w-11 shrink-0 bg-[#0d1422] border-r border-[#1a2538] text-slate-500 text-right pr-2.5 py-3 select-none overflow-hidden"
        >
          {lines.map((_, idx) => (
            <div key={idx}>{idx + 1}</div>
          ))}
        </div>
        <div className="relative flex-1 overflow-hidden">
          <pre
            ref={preRef}
            aria-hidden="true"
            className="absolute inset-0 m-0 p-3 overflow-hidden pointer-events-none whitespace-pre font-mono text-[13px] leading-[1.55] text-slate-200"
            dangerouslySetInnerHTML={{ __html: highlightedHtml }}
          />
          <textarea
            value={value}
            readOnly={readOnly}
            onScroll={handleScroll}
            onChange={(e) => onChange?.(e.target.value)}
            spellCheck={false}
            className="relative w-full h-full m-0 p-3 bg-transparent text-transparent caret-sky-400 resize-none focus:outline-none whitespace-pre overflow-auto font-mono text-[13px] leading-[1.55] selection:bg-sky-500/25"
          />
        </div>
      </div>
    </div>
  );
};
