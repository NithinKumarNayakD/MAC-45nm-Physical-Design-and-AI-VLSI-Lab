import React from "react";
import type { VCDData } from "../types";

interface WaveformViewerProps {
  vcd: VCDData;
  downloadUrl?: string;
}

export const WaveformViewer: React.FC<WaveformViewerProps> = ({ vcd, downloadUrl }) => {
  if (!vcd.available || vcd.signals.length === 0 || vcd.rows.length === 0) {
    return (
      <div className="rounded-lg border border-[#1f2c42] bg-[#0d1422] p-4 text-sm text-slate-400">
        No VCD waveform data captured. Add <code>$dumpfile("waveform.vcd"); $dumpvars(0, tb);</code> to your testbench to view timing waveforms.
      </div>
    );
  }

  const rows = vcd.rows.slice(0, 40);
  const stepWidth = 54;
  const labelWidth = 130;
  const rowHeight = 36;
  const svgWidth = labelWidth + rows.length * stepWidth + 24;
  const svgHeight = 30 + vcd.signals.length * rowHeight;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between text-xs text-slate-400">
        <span>
          Timescale: <code className="text-sky-400">{vcd.timescale}</code> · Signals:{" "}
          <strong className="text-slate-200">{vcd.signals.length}</strong> · Samples:{" "}
          <strong className="text-slate-200">{vcd.rows.length}</strong>
        </span>
        {downloadUrl && (
          <a
            href={downloadUrl}
            className="px-3 py-1 rounded bg-sky-500/15 border border-sky-500/40 text-sky-300 hover:bg-sky-500/25 transition font-medium"
          >
            Download .VCD
          </a>
        )}
      </div>

      <div className="rounded-lg border border-[#1f2c42] bg-[#080c14] overflow-x-auto p-2">
        <svg width={svgWidth} height={svgHeight} className="font-mono text-[11px]">
          {rows.map((r, i) => (
            <g key={i}>
              <line
                x1={labelWidth + i * stepWidth}
                y1={20}
                x2={labelWidth + i * stepWidth}
                y2={svgHeight}
                stroke="#162032"
                strokeDasharray="2 3"
              />
              <text x={labelWidth + i * stepWidth + 4} y={14} fill="#64748b">
                @{r.time}
              </text>
            </g>
          ))}

          {vcd.signals.map((sig, sIdx) => {
            const topY = 28 + sIdx * rowHeight;
            const highY = topY + 6;
            const lowY = topY + 24;
            const midY = topY + 15;

            const isScalar = rows.every((r) => ["0", "1", "x", "X", "z", "Z"].includes(r[sig] ?? "x"));

            let scalarPath = "";
            if (isScalar) {
              rows.forEach((r, i) => {
                const x0 = labelWidth + i * stepWidth;
                const x1 = x0 + stepWidth;
                const val = r[sig] ?? "x";
                const y = val === "1" ? highY : val === "0" ? lowY : midY;
                if (i === 0) {
                  scalarPath += `M ${x0} ${y} L ${x1} ${y}`;
                } else {
                  const prevVal = rows[i - 1][sig] ?? "x";
                  const prevY = prevVal === "1" ? highY : prevVal === "0" ? lowY : midY;
                  if (prevY !== y) {
                    scalarPath += ` L ${x0} ${y}`;
                  }
                  scalarPath += ` L ${x1} ${y}`;
                }
              });
            }

            return (
              <g key={sig}>
                <rect x={0} y={topY} width={labelWidth - 8} height={28} rx={4} fill="#0f1726" />
                <text x={8} y={topY + 18} fill="#cbd5e1" fontSize="11">
                  {sig.length > 16 ? `${sig.slice(0, 15)}…` : sig}
                </text>

                {isScalar ? (
                  <path d={scalarPath} fill="none" stroke="#34d399" strokeWidth={1.8} />
                ) : (
                  rows.map((r, i) => {
                    const x0 = labelWidth + i * stepWidth;
                    const val = r[sig] ?? "x";
                    return (
                      <g key={i}>
                        <rect
                          x={x0 + 1}
                          y={highY}
                          width={stepWidth - 2}
                          height={18}
                          rx={2}
                          fill="#0f2338"
                          stroke="#38bdf8"
                          strokeWidth={1}
                        />
                        <text x={x0 + 5} y={highY + 13} fill="#7dd3fc" fontSize="10">
                          {val.length > 6 ? val.slice(-6) : val}
                        </text>
                      </g>
                    );
                  })
                )}
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
};
