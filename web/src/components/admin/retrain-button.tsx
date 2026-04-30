"use client";

import { useState } from "react";

export function RetrainButton() {
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  async function run() {
    setLoading(true);
    const response = await fetch("/api/admin/modelo/reentrenar", { method: "POST" });
    const data = await response.json().catch(() => ({}));
    setLoading(false);
    setMessage(response.ok ? (data.estado || "reentreno iniciado") : "Acceso admin requerido.");
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <button onClick={run} disabled={loading} className="h-10 rounded-md bg-slate-800 px-4 text-sm font-semibold text-white ring-1 ring-slate-700 transition hover:bg-slate-700 disabled:opacity-60">
        {loading ? "Iniciando..." : "Reentrenar"}
      </button>
      {message && <p className="text-xs text-slate-400">{message}</p>}
    </div>
  );
}
