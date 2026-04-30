import { Activity, Target, TrendingUp, Trophy } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { getTodayMatches, getUpcomingMatches } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { MatchCard } from "@/components/match/match-card";
import { XGTimeline } from "@/components/charts/xg-timeline";

export default async function DashboardPage() {
  const [today, upcoming] = await Promise.all([getTodayMatches(), getUpcomingMatches()]);
  const featured = [...today.partidos, ...upcoming.partidos].slice(0, 4);
  const stats: Array<[LucideIcon, string, number]> = [
    [Trophy, "Partidos hoy", today.total],
    [Activity, "Proximos 7 dias", upcoming.total],
    [Target, "Ligas core", 10],
    [TrendingUp, "Value picks", featured.filter((m) => Number(m.ev_max || 0) > 0).length],
  ];

  return (
    <div className="space-y-6">
      <section className="grid gap-3 md:grid-cols-4">
        {stats.map(([Icon, label, value]) => (
          <Card key={label} className="p-4">
            <div className="flex items-center justify-between">
              <p className="text-sm text-slate-400">{label}</p>
              <Icon className="h-4 w-4 text-emerald-300" />
            </div>
            <p className="mt-3 text-2xl font-black text-white">{value}</p>
          </Card>
        ))}
      </section>
      <section className="grid gap-4 xl:grid-cols-[1fr_360px]">
        <div className="space-y-3">
          <h2 className="text-base font-semibold text-white">Partidos priorizados</h2>
          <div className="grid gap-3 md:grid-cols-2">
            {featured.map((match) => <MatchCard key={match.fixture_id || `${match.local}-${match.visitante}`} match={match} pro />)}
          </div>
        </div>
        <Card className="p-4">
          <h2 className="mb-3 text-base font-semibold text-white">Ritmo xG demo</h2>
          <XGTimeline />
        </Card>
      </section>
    </div>
  );
}
