"use client";

import { useState } from "react";

export function SubscribeButton() {
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  async function subscribe() {
    setLoading(true);
    setMessage("");
    const response = await fetch("/api/subscriptions/create", { method: "POST" });
    const data = await response.json().catch(() => ({}));
    setLoading(false);

    if (data.init_point) {
      window.location.href = data.init_point;
      return;
    }

    setMessage(data.estado === "pendiente_configuracion" ? "Mercado Pago pendiente de configurar." : "Inicia sesion para activar PRO.");
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <button onClick={subscribe} disabled={loading} className="h-10 rounded-md bg-emerald-500 px-4 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-60">
        {loading ? "Procesando..." : "Activar PRO"}
      </button>
      {message && <p className="text-xs text-slate-400">{message}</p>}
    </div>
  );
}
