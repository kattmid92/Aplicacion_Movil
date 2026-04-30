import { SERVER_API_URL } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { RetrainButton } from "@/components/admin/retrain-button";

async function getMetricas() {
  try {
    const response = await fetch(`${SERVER_API_URL}/api/v1/modelo/metricas`, { cache: "no-store" });
    if (!response.ok) throw new Error("sin metricas");
    return response.json();
  } catch {
    return { modelo: "Dixon-Coles + calibracion", temporada: 2026, estado: "pendiente" };
  }
}

export default async function AdminModeloPage() {
  const metricas = await getMetricas();
  return (
    <div className="space-y-4">
      <Card className="flex flex-col gap-3 p-5 md:flex-row md:items-center md:justify-between">
        <div>
          <h2 className="text-xl font-bold text-white">Modelo</h2>
          <p className="mt-1 text-sm text-slate-400">Metricas operativas y reentreno incremental 2026.</p>
        </div>
        <RetrainButton />
      </Card>
      <Card className="p-5">
        <pre className="overflow-auto text-sm text-slate-300">{JSON.stringify(metricas, null, 2)}</pre>
      </Card>
    </div>
  );
}
