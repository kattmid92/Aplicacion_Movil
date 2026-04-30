import Link from "next/link";
import { Lock, TrendingUp } from "lucide-react";
import type { Match } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { ProbabilityBar } from "./probability-bar";

export function riskTone(confianza?: string) {
  if (confianza === "alta") return "green";
  if (confianza === "baja") return "red";
  return "amber";
}

export function MatchCard({ match, pro = false }: { match: Match; pro?: boolean }) {
  const id = encodeURIComponent(match.fixture_id || match.id || `${match.local}-${match.visitante}`);
  const ev = Number(match.ev_max || match.ev_local || match.ev_empate || match.ev_visitante || 0);
  return (
    <Card className="p-4">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <p className="text-xs text-slate-500">{match.liga} · {match.fecha} {match.hora}</p>
          <Link href={`/dashboard/partidos/${id}`} className="mt-1 block text-base font-semibold text-white hover:text-emerald-300">
            {match.local} vs {match.visitante}
          </Link>
        </div>
        <Badge tone={riskTone(match.confianza)}>{match.confianza || "media"}</Badge>
      </div>
      <ProbabilityBar home={Number(match.pl || 0)} draw={Number(match.pe || 0)} away={Number(match.pv || 0)} />
      <div className="mt-4 flex items-center justify-between text-sm">
        <span className="text-slate-400">Over 2.5: {Math.round(Number(match.over25 || 0) * 100)}%</span>
        {pro && ev > 0 ? (
          <Badge tone="amber"><TrendingUp className="h-3 w-3" /> EV +{(ev * 100).toFixed(1)}%</Badge>
        ) : (
          <Badge><Lock className="h-3 w-3" /> PRO</Badge>
        )}
      </div>
    </Card>
  );
}
