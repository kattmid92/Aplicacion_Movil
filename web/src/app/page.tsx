import { ArrowRight, BarChart3, Brain, LineChart, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { MatchCard } from "@/components/match/match-card";
import { demoMatches } from "@/lib/api";

export default function Home() {
  return (
    <main className="min-h-screen bg-[#0A0E17]">
      <section className="mx-auto grid min-h-[88vh] max-w-7xl grid-cols-1 gap-10 px-4 py-10 lg:grid-cols-[1fr_520px] lg:items-center lg:px-8">
        <div>
          <div className="mb-5 inline-flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-300">
            <ShieldCheck className="h-4 w-4" /> 22 capas | 59.5% accuracy | Peru-first
          </div>
          <h1 className="max-w-4xl text-5xl font-black leading-tight text-white lg:text-7xl">FutbolIA</h1>
          <p className="mt-5 max-w-2xl text-lg leading-8 text-slate-300">
            Predicciones de futbol impulsadas por modelos estadisticos, ML, cuotas de mercado y control de riesgo transparente.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button href="/dashboard"><ArrowRight className="h-4 w-4" /> Ver partidos de hoy</Button>
            <Button href="/register" variant="secondary">Crear cuenta</Button>
          </div>
          <div className="mt-10 grid max-w-2xl grid-cols-3 gap-3">
            {[
              ["59.5%", "accuracy 1X2"],
              ["29k+", "partidos analizados"],
              ["13", "ligas priorizadas"],
            ].map(([value, label]) => (
              <Card key={label} className="p-4">
                <div className="mono text-2xl font-bold text-white">{value}</div>
                <div className="text-xs text-slate-500">{label}</div>
              </Card>
            ))}
          </div>
        </div>
        <div className="space-y-3">
          {demoMatches.map((match) => <MatchCard key={match.fixture_id} match={match} pro />)}
        </div>
      </section>

      <section className="border-y border-slate-800 bg-slate-950 px-4 py-14 lg:px-8">
        <div className="mx-auto grid max-w-7xl gap-4 md:grid-cols-3">
          {[
            [BarChart3, "Analizamos 30+ variables por partido", "Forma, ELO, H2H, fatiga, mercado, clima y xG."],
            [Brain, "Modelos combinados", "Dixon-Coles, Poisson bivariado, XGBoost y calibracion por liga."],
            [LineChart, "Value picks beta", "EV positivo cuando tu cuota estimada supera al mercado."],
          ].map(([Icon, title, body]) => (
            <Card key={title as string} className="p-5">
              <Icon className="mb-4 h-6 w-6 text-emerald-400" />
              <h2 className="font-bold text-white">{title as string}</h2>
              <p className="mt-2 text-sm leading-6 text-slate-400">{body as string}</p>
            </Card>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-4 py-14 lg:px-8">
        <h2 className="text-2xl font-bold text-white">Beta privada</h2>
        <div className="mt-5 grid gap-4 md:grid-cols-2">
          <Card className="p-6">
            <h3 className="text-xl font-bold">Acceso de prueba</h3>
            <p className="mt-2 text-slate-400">Registro con email, sin Google directo y sin cobro durante la beta.</p>
            <Button href="/register" variant="secondary" className="mt-5">Crear cuenta</Button>
          </Card>
          <Card className="border-emerald-500/40 p-6">
            <h3 className="text-xl font-bold">Funciones completas</h3>
            <p className="mt-2 text-slate-400">Value picks, marcador exacto, in-play, cuotas propias y riesgo detallado abiertos para testers.</p>
            <Button href="/dashboard/value-picks" className="mt-5">Ver value picks</Button>
          </Card>
        </div>
        <p className="mt-8 text-xs text-slate-500">Las predicciones son informacion estadistica. No garantizan resultados ni constituyen consejo financiero.</p>
      </section>
    </main>
  );
}
