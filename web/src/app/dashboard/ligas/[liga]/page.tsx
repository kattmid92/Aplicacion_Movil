import { SERVER_API_URL } from "@/lib/api";
import { Card } from "@/components/ui/card";

type Row = {
  equipo?: string;
  pts?: number;
  pj?: number;
  gf?: number;
  gc?: number;
};

async function getTabla(liga: string): Promise<Row[]> {
  try {
    const response = await fetch(`${SERVER_API_URL}/api/v1/ligas/${encodeURIComponent(liga)}/tabla`, { cache: "no-store" });
    if (!response.ok) throw new Error("sin tabla");
    const data = await response.json();
    return data.tabla || [];
  } catch {
    return [
      { equipo: "Equipo A", pts: 63, pj: 29, gf: 58, gc: 24 },
      { equipo: "Equipo B", pts: 59, pj: 29, gf: 51, gc: 27 },
      { equipo: "Equipo C", pts: 55, pj: 29, gf: 46, gc: 31 },
    ];
  }
}

export default async function LigaDetallePage({ params }: { params: { liga: string } }) {
  const liga = decodeURIComponent(params.liga);
  const tabla = await getTabla(liga);
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-slate-800 p-5">
        <p className="text-sm text-slate-500">Tabla y forma</p>
        <h2 className="text-xl font-bold text-white">{liga}</h2>
      </div>
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-900 text-slate-400">
          <tr>
            <th className="px-4 py-3">Equipo</th>
            <th className="px-4 py-3">PJ</th>
            <th className="px-4 py-3">GF</th>
            <th className="px-4 py-3">GC</th>
            <th className="px-4 py-3">Pts</th>
          </tr>
        </thead>
        <tbody>
          {tabla.map((row) => (
            <tr key={row.equipo} className="border-t border-slate-800">
              <td className="px-4 py-3 text-white">{row.equipo}</td>
              <td className="px-4 py-3">{row.pj ?? "-"}</td>
              <td className="px-4 py-3">{row.gf ?? "-"}</td>
              <td className="px-4 py-3">{row.gc ?? "-"}</td>
              <td className="px-4 py-3 font-bold text-emerald-300">{row.pts ?? "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
