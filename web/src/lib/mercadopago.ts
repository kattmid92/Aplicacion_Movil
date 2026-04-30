import { loadMercadoPago } from "@mercadopago/sdk-js";

declare global {
  interface Window {
    MercadoPago?: new (publicKey: string, options?: Record<string, unknown>) => unknown;
  }
}

export async function initMercadoPago() {
  const publicKey = process.env.NEXT_PUBLIC_MERCADOPAGO_PUBLIC_KEY;
  if (!publicKey) return null;
  await loadMercadoPago();
  return window.MercadoPago ? new window.MercadoPago(publicKey, { locale: "es-PE" }) : null;
}
