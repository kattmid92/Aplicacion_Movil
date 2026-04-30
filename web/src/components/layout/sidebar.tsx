import Link from "next/link";
import { Activity, BarChart3, Gauge, Home, Shield, Trophy, Zap } from "lucide-react";
import type { LucideIcon } from "lucide-react";

const items: Array<[LucideIcon, string, string]> = [
  [Home, "Resumen", "/dashboard"],
  [Trophy, "Partidos", "/dashboard/partidos"],
  [BarChart3, "Ligas", "/dashboard/ligas"],
  [Zap, "Value Picks", "/dashboard/value-picks"],
  [Activity, "En vivo", "/dashboard/en-vivo"],
  [Gauge, "Historico", "/dashboard/historico"],
];

const adminItems: Array<[LucideIcon, string, string]> = [
  [Shield, "Admin", "/dashboard/admin"],
];

export function Sidebar({ showAdmin = false }: { showAdmin?: boolean }) {
  const visibleItems = showAdmin ? [...items, ...adminItems] : items;

  return (
    <aside className="hidden w-64 border-r border-slate-800 bg-slate-950 px-4 py-5 lg:block">
      <Link href="/" className="mb-8 flex items-center gap-3">
        <div className="grid h-9 w-9 place-items-center rounded-md bg-emerald-500 font-black text-slate-950">F</div>
        <div>
          <div className="font-bold text-white">FutbolIA</div>
          <div className="text-xs text-slate-500">Prediccion cuantitativa</div>
        </div>
      </Link>
      <nav className="space-y-1">
        {visibleItems.map(([Icon, label, href]) => (
          <Link key={href} href={href} className="flex items-center gap-3 rounded-md px-3 py-2 text-sm text-slate-300 hover:bg-slate-900 hover:text-white">
            <Icon className="h-4 w-4" />
            {label}
          </Link>
        ))}
      </nav>
    </aside>
  );
}
