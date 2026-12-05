import React from "react";

interface DiffViewerProps {
  originalCode: string;
  correctedCode: string;
  unifiedDiff?: string;
  changedLines?: {
    type: string;
    original_start: number;
    original_end: number;
    corrected_start: number;
    corrected_end: number;
    removed: string[];
    added: string[];
  }[];
  relevantLines?: number[];
}

export const DiffViewer: React.FC<DiffViewerProps> = ({
  originalCode,
  correctedCode,
  unifiedDiff,
  changedLines = [],
  relevantLines = [],
}) => {
  const origLines = (originalCode || "").split("\n");
  const corrLines = (correctedCode || "").split("\n");

  const removedLineSet = new Set<number>();
  const addedLineSet = new Set<number>();
  changedLines.forEach((c) => {
    for (let ln = c.original_start; ln <= c.original_end; ln++) removedLineSet.add(ln);
    for (let ln = c.corrected_start; ln <= c.corrected_end; ln++) addedLineSet.add(ln);
  });
  relevantLines.forEach((ln) => removedLineSet.add(ln));

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <div className="rounded-lg border border-[#1f2c42] bg-[#080c14] overflow-hidden">
          <div className="px-3 py-1.5 bg-[#0f1623] border-b border-[#1f2c42] text-xs font-mono text-rose-300">
            Original RTL ({origLines.length} lines)
          </div>
          <div className="p-2 font-mono text-xs max-h-72 overflow-auto">
            {origLines.map((ln, idx) => {
              const lineNum = idx + 1;
              const isChanged = removedLineSet.has(lineNum);
              return (
                <div
                  key={idx}
                  className={`flex gap-3 px-2 py-0.5 rounded ${isChanged ? "bg-rose-500/15 text-rose-200" : "text-slate-300"}`}
                >
                  <span className="w-7 text-right text-slate-500 select-none shrink-0">{lineNum}</span>
                  <span className="whitespace-pre">{ln || " "}</span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="rounded-lg border border-[#1f2c42] bg-[#080c14] overflow-hidden">
          <div className="px-3 py-1.5 bg-[#0f1623] border-b border-[#1f2c42] text-xs font-mono text-emerald-300">
            AI-Corrected RTL ({corrLines.length} lines)
          </div>
          <div className="p-2 font-mono text-xs max-h-72 overflow-auto">
            {corrLines.map((ln, idx) => {
              const lineNum = idx + 1;
              const isAdded = addedLineSet.has(lineNum);
              return (
                <div
                  key={idx}
                  className={`flex gap-3 px-2 py-0.5 rounded ${isAdded ? "bg-emerald-500/15 text-emerald-200" : "text-slate-300"}`}
                >
                  <span className="w-7 text-right text-slate-500 select-none shrink-0">{lineNum}</span>
                  <span className="whitespace-pre">{ln || " "}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {unifiedDiff && (
        <div className="rounded-lg border border-[#1f2c42] bg-[#070b12] overflow-hidden">
          <div className="px-3 py-1.5 bg-[#0f1623] border-b border-[#1f2c42] text-xs font-mono text-sky-300">
            Unified Diff
          </div>
          <pre className="p-3 text-xs font-mono overflow-auto max-h-48 whitespace-pre">
            {unifiedDiff.split("\n").map((line, i) => (
              <div
                key={i}
                className={
                  line.startsWith("+") && !line.startsWith("+++")
                    ? "text-emerald-300"
                    : line.startsWith("-") && !line.startsWith("---")
                    ? "text-rose-300"
                    : line.startsWith("@@")
                    ? "text-sky-400"
                    : "text-slate-400"
                }
              >
                {line}
              </div>
            ))}
          </pre>
        </div>
      )}
    </div>
  );
};
