import Link from "next/link";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

const ligas = [
  ["Premier League", "Top Europa"],
  ["La Liga", "Top Europa"],
  ["Serie A", "Top Europa"],
  ["Bundesliga", "Top Europa"],
  ["Ligue 1", "Top Europa"],
  ["Champions League", "Top Europa"],
  ["Europa League", "Top Europa"],
  ["Liga 1 Peru", "Peru"],
  ["Copa Libertadores", "Sudamerica"],
  ["Copa Sudamericana", "Sudamerica"],
];

export default function LigasPage() {
  return (
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {ligas.map(([liga, grupo]) => (
        <Link key={liga} href={`/dashboard/ligas/${encodeURIComponent(liga)}`}>
          <Card className="p-4 transition hover:border-emerald-500/60">
            <div className="flex items-center justify-between gap-3">
              <h2 className="font-semibold text-white">{liga}</h2>
              <Badge tone={grupo === "Top Europa" ? "green" : "amber"}>{grupo}</Badge>
            </div>
          </Card>
        </Link>
      ))}
    </div>
  );
}
