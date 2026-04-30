import { apiFetch } from "@/lib/api";
import type { MatchResponse } from "@/lib/types";
import { MatchCard } from "@/components/match/match-card";

export default async function EnVivoPage() {
  const data = await apiFetch<MatchResponse>("/api/v1/en-vivo").catch(() => ({ total: 0, partidos: [] }));
  return (
    <div className="space-y-3">
      <h2 className="text-base font-semibold text-white">Partidos en vivo</h2>
      {data.partidos.length ? (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {data.partidos.map((match) => <MatchCard key={match.fixture_id || `${match.local}-${match.visitante}`} match={match} pro />)}
        </div>
      ) : (
        <div className="rounded-md border border-slate-800 bg-slate-900 p-5 text-sm text-slate-400">No hay partidos en vivo con prediccion disponible.</div>
      )}
    </div>
  );
}
