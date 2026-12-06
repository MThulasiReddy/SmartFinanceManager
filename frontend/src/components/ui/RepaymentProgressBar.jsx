import React from "react";

export function RepaymentProgressBar({ collected = 0, total = 0, compact = false }) {
  const totalNum = Number(total || 0);
  const collectedNum = Number(collected || 0);
  const rawPct = totalNum > 0 ? (collectedNum / totalNum) * 100 : 0;
  const pct = Math.min(100, Math.max(0, Math.round(rawPct)));
  const remPct = Math.max(0, 100 - pct);

  if (compact) {
    return (
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-[11px]">
          <span className="font-bold text-emerald-600">COMPLETED ({pct}%)</span>
          <span className="font-semibold text-slate-500">REMAINING ({remPct}%)</span>
        </div>
        <div className="relative h-2.5 w-full overflow-hidden rounded-full border border-slate-200 bg-slate-100">
          <div
            className="h-full rounded-full bg-emerald-600 transition-all duration-300"
            style={{ width: `${pct}%` }}
          />
        </div>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm space-y-2">
      <div className="relative flex items-center justify-between text-xs pt-5">
        <span className="font-extrabold tracking-wide text-emerald-600">COMPLETED ({pct}%)</span>
        <div
          className="absolute top-0 -translate-x-1/2 flex flex-col items-center pointer-events-none"
          style={{ left: `clamp(1.25rem, ${pct}%, calc(100% - 1.25rem))` }}
        >
          <span className="rounded bg-emerald-600 px-1.5 py-0.5 text-[11px] font-extrabold leading-none text-white shadow-sm">
            {pct}%
          </span>
          <span className="h-1.5 w-1.5 -mt-0.5 rotate-45 bg-emerald-600" />
        </div>
        <span className="font-bold tracking-wide text-slate-500">REMAINING ({remPct}%)</span>
      </div>

      <div className="relative h-5 w-full overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
        {/* Subtle vertical grid divisions */}
        <div className="pointer-events-none absolute inset-0 grid grid-cols-10 divide-x divide-slate-200/70">
          {Array.from({ length: 10 }).map((_, idx) => (
            <div key={idx} />
          ))}
        </div>
        <div
          className="relative z-10 h-full bg-emerald-600 transition-all duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}
