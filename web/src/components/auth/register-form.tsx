"use client";

import type { FormEvent } from "react";
import { useState } from "react";
import { signIn } from "next-auth/react";
import { API_URL } from "@/lib/api";

export function RegisterForm() {
  const [message, setMessage] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const email = String(formData.get("email") || "");
    const password = String(formData.get("password") || "");
    const payload = {
      nombre: formData.get("name"),
      email,
      password,
    };
    const response = await fetch(`${API_URL}/api/v1/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (response.ok) {
      await signIn("credentials", { email, password, callbackUrl: "/dashboard" });
      return;
    }
    setMessage("No se pudo crear la cuenta.");
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <input name="name" className="w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm" placeholder="nombre" />
      <input name="email" className="w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm" placeholder="email" />
      <input name="password" className="w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm" placeholder="password" type="password" />
      <button className="h-10 w-full rounded-md bg-emerald-500 font-semibold text-slate-950">Crear cuenta</button>
      {message && <p className="text-sm text-slate-400">{message}</p>}
    </form>
  );
}
