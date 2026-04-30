import Link from "next/link";
import { LoginForm } from "@/components/auth/login-form";
import { Card } from "@/components/ui/card";

export default function LoginPage() {
  return (
    <main className="grid min-h-screen place-items-center bg-slate-950 px-4 py-10 text-slate-100">
      <Card className="w-full max-w-md p-6">
        <Link href="/" className="mb-6 inline-flex items-center gap-3">
          <span className="grid h-9 w-9 place-items-center rounded-md bg-emerald-500 font-black text-slate-950">F</span>
          <span className="font-bold text-white">FutbolIA</span>
        </Link>
        <h1 className="text-2xl font-bold text-white">Entrar</h1>
        <p className="mt-2 text-sm text-slate-400">Accede a predicciones, ligas priorizadas y value picks.</p>
        <div className="mt-6">
          <LoginForm />
        </div>
        <p className="mt-5 text-sm text-slate-400">
          No tienes cuenta? <Link href="/register" className="text-emerald-300">Crear cuenta</Link>
        </p>
      </Card>
    </main>
  );
}
