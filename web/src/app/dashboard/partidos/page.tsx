import { getTodayMatches, getUpcomingMatches } from "@/lib/api";
import { MatchCard } from "@/components/match/match-card";

export default async function PartidosPage() {
  const [today, upcoming] = await Promise.all([getTodayMatches(), getUpcomingMatches()]);
  return (
    <div className="space-y-7">
      <section>
        <h2 className="mb-3 text-base font-semibold text-white">Hoy</h2>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {today.partidos.map((match) => <MatchCard key={match.fixture_id || `${match.local}-${match.visitante}`} match={match} pro />)}
        </div>
      </section>
      <section>
        <h2 className="mb-3 text-base font-semibold text-white">Proximos</h2>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {upcoming.partidos.map((match) => <MatchCard key={match.fixture_id || `${match.local}-${match.visitante}`} match={match} pro />)}
        </div>
      </section>
    </div>
  );
}
