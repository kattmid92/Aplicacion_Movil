import type { ReactNode } from "react";

export function Badge({ children, tone = "slate" }: { children: ReactNode; tone?: "green" | "amber" | "red" | "slate" }) {
  const tones = {
    green: "border-emerald-500/50 bg-emerald-500/10 text-emerald-300",
    amber: "border-amber-500/50 bg-amber-500/10 text-amber-300",
    red: "border-red-500/50 bg-red-500/10 text-red-300",
    slate: "border-slate-700 bg-slate-800 text-slate-300",
  };
  return <span className={`inline-flex items-center rounded px-2 py-1 text-xs font-semibold ${tones[tone]}`}>{children}</span>;
}
