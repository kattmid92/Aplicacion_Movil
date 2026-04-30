import { TrendingUp } from "lucide-react";
import { getUpcomingMatches } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { SubscribeButton } from "@/components/billing/subscribe-button";

export default async function ValuePicksPage() {
  const upcoming = await getUpcomingMatches();
  const picks = upcoming.partidos
    .filter((match) => Number(match.ev_max || match.ev_local || 0) >= 0)
    .slice(0, 8);

  return (
    <div className="space-y-4">
      <Card className="flex flex-col gap-3 p-5 md:flex-row md:items-center md:justify-between">
        <div>
          <h2 className="text-xl font-bold text-white">Value picks PRO</h2>
          <p className="mt-1 text-sm text-slate-400">Filtro por EV positivo, confianza y ligas priorizadas.</p>
        </div>
        <SubscribeButton />
      </Card>
      <div className="grid gap-3">
        {picks.map((match) => (
          <Card key={match.fixture_id || `${match.local}-${match.visitante}`} className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-xs text-slate-500">{match.liga} | {match.fecha}</p>
                <h3 className="font-semibold text-white">{match.local} vs {match.visitante}</h3>
              </div>
              <Badge tone="amber"><TrendingUp className="h-3 w-3" /> EV +{(Number(match.ev_max || 0) * 100).toFixed(1)}%</Badge>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
