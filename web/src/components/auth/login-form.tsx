"use client";

import { useState } from "react";
import { signIn } from "next-auth/react";
import { Button } from "@/components/ui/button";

export function LoginForm() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  return (
    <div className="space-y-3">
      <input className="w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm" placeholder="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      <input className="w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm" placeholder="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <button className="h-10 w-full rounded-md bg-emerald-500 font-semibold text-slate-950" onClick={() => signIn("credentials", { email, password, callbackUrl: "/dashboard" })}>Entrar</button>
      <Button variant="secondary" className="w-full" href="/api/auth/signin">Google OAuth</Button>
    </div>
  );
}
