import Link from "next/link";
import { Card } from "@/components/ui/card";

const links = [
  ["Usuarios", "/dashboard/admin/usuarios", "Beta, roles y administradores"],
  ["Scrapers", "/dashboard/admin/scrapers", "Estado de fuentes y frecuencia"],
  ["Modelo", "/dashboard/admin/modelo", "Metricas, backtest y reentreno"],
];

export default function AdminPage() {
  return (
    <div className="grid gap-3 md:grid-cols-3">
      {links.map(([label, href, desc]) => (
        <Link key={href} href={href}>
          <Card className="h-full p-4 transition hover:border-emerald-500/60">
            <h2 className="font-semibold text-white">{label}</h2>
            <p className="mt-2 text-sm text-slate-400">{desc}</p>
          </Card>
        </Link>
      ))}
    </div>
  );
}
