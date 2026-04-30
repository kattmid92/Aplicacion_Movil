import { SERVER_API_URL } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

type Scraper = { nombre?: string; estado?: string; prioridad?: string; activo?: boolean };

async function getScrapers(): Promise<Scraper[]> {
  try {
    const response = await fetch(`${SERVER_API_URL}/api/v1/scrapers/estado`, { cache: "no-store" });
    if (!response.ok) throw new Error("sin estado");
    const data = await response.json();
    return data.scrapers || [];
  } catch {
    return [
      { nombre: "football_data_historico", estado: "activo", prioridad: "Top Europa", activo: true },
      { nombre: "espn_fixtures", estado: "activo", prioridad: "Top Europa + Peru", activo: true },
      { nombre: "understat_xg", estado: "fallback", prioridad: "xG Top Europa", activo: true },
    ];
  }
}

export default async function AdminScrapersPage() {
  const scrapers = await getScrapers();
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-slate-800 p-5">
        <h2 className="text-xl font-bold text-white">Scrapers</h2>
      </div>
      <div className="divide-y divide-slate-800">
        {scrapers.map((scraper) => (
          <div key={scraper.nombre} className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <p className="font-semibold text-white">{scraper.nombre}</p>
              <p className="text-sm text-slate-400">{scraper.prioridad || "Producto"}</p>
            </div>
            <Badge tone={scraper.activo ? "green" : "slate"}>{scraper.estado || "pendiente"}</Badge>
          </div>
        ))}
      </div>
    </Card>
  );
}
