import Link from "next/link";
import { RegisterForm } from "@/components/auth/register-form";
import { Card } from "@/components/ui/card";

export default function RegisterPage() {
  return (
    <main className="grid min-h-screen place-items-center bg-slate-950 px-4 py-10 text-slate-100">
      <Card className="w-full max-w-md p-6">
        <Link href="/" className="mb-6 inline-flex items-center gap-3">
          <span className="grid h-9 w-9 place-items-center rounded-md bg-emerald-500 font-black text-slate-950">F</span>
          <span className="font-bold text-white">FutbolIA</span>
        </Link>
        <h1 className="text-2xl font-bold text-white">Crear cuenta</h1>
        <p className="mt-2 text-sm text-slate-400">Plan FREE para comenzar y upgrade PRO cuando quieras.</p>
        <div className="mt-6">
          <RegisterForm />
        </div>
        <p className="mt-5 text-sm text-slate-400">
          Ya tienes cuenta? <Link href="/login" className="text-emerald-300">Entrar</Link>
        </p>
      </Card>
    </main>
  );
}
