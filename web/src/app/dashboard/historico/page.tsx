import { Card } from "@/components/ui/card";

export default function HistoricoPage() {
  return (
    <Card className="p-5">
      <h2 className="text-xl font-bold text-white">Historico PRO</h2>
      <p className="mt-2 text-sm text-slate-400">Predicciones cerradas, resultados y trazabilidad quedan disponibles desde el backend protegido.</p>
      <div className="mt-5 grid gap-3 md:grid-cols-3">
        {["Predicciones", "Backtest", "Calibracion"].map((label, index) => (
          <div key={label} className="rounded-md bg-slate-800 p-4">
            <p className="text-sm text-slate-400">{label}</p>
            <p className="mt-2 text-2xl font-black text-white">{index === 0 ? "jsonl" : "2026"}</p>
          </div>
        ))}
      </div>
    </Card>
  );
}
