export function XGTimeline() {
  return (
    <div className="h-40 rounded-lg border border-slate-800 bg-slate-950 p-4">
      <div className="flex h-full items-end gap-2">
        {[14, 22, 20, 35, 46, 42, 58, 64, 78, 88].map((v, i) => (
          <div key={i} className="flex flex-1 flex-col items-center gap-2">
            <div className="w-full rounded-t bg-emerald-500/70" style={{ height: `${v}%` }} />
            <span className="text-[10px] text-slate-500">{i * 10}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
