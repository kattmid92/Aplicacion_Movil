export function ProbabilityBar({ home, draw, away }: { home: number; draw: number; away: number }) {
  const h = Math.round((home || 0) * 100);
  const d = Math.round((draw || 0) * 100);
  const a = Math.round((away || 0) * 100);
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-3 gap-2 text-xs font-semibold text-slate-300">
        <span>Local {h}%</span>
        <span className="text-center">Empate {d}%</span>
        <span className="text-right">Visita {a}%</span>
      </div>
      <div className="flex h-2 overflow-hidden rounded bg-slate-800">
        <div className="bg-emerald-500" style={{ width: `${h}%` }} />
        <div className="bg-amber-500" style={{ width: `${d}%` }} />
        <div className="bg-red-500" style={{ width: `${a}%` }} />
      </div>
    </div>
  );
}
