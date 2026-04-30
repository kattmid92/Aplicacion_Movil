import { demoMatches, apiFetch } from "@/lib/api";
import type { Match } from "@/lib/types";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ProbabilityBar } from "@/components/match/probability-bar";
import { ScorePrediction } from "@/components/match/score-prediction";
import { XGTimeline } from "@/components/charts/xg-timeline";

async function getMatch(id: string): Promise<Match> {
  return apiFetch<Match>(`/api/v1/partidos/${encodeURIComponent(id)}`).catch(() => (
    demoMatches.find((m) => (m.fixture_id || m.id) === id) || demoMatches[0]
  ));
}

export default async function PartidoDetallePage({ params }: { params: { id: string } }) {
  const match = await getMatch(decodeURIComponent(params.id));
  return (
    <div className="space-y-4">
      <Card className="p-5">
        <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-sm text-slate-500">{match.liga} | {match.fecha} {match.hora}</p>
            <h2 className="mt-1 text-2xl font-black text-white">{match.local} vs {match.visitante}</h2>
          </div>
          <Badge tone="green">{match.confianza || "media"}</Badge>
        </div>
        <ProbabilityBar home={Number(match.pl || 0)} draw={Number(match.pe || 0)} away={Number(match.pv || 0)} />
      </Card>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card className="p-5">
          <h3 className="mb-4 font-semibold text-white">Marcador exacto</h3>
          <ScorePrediction />
        </Card>
        <Card className="p-5">
          <h3 className="mb-4 font-semibold text-white">xG timeline</h3>
          <XGTimeline />
        </Card>
      </div>
    </div>
  );
}
