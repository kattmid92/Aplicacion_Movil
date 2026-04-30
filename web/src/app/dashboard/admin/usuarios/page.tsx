import { Card } from "@/components/ui/card";

export default function AdminUsuariosPage() {
  return (
    <Card className="p-5">
      <h2 className="text-xl font-bold text-white">Usuarios</h2>
      <p className="mt-2 text-sm text-slate-400">La administracion de usuarios queda protegida por el backend. Roles soportados: FREE, PRO y admin.</p>
    </Card>
  );
}
