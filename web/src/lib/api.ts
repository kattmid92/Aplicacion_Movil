import type { Match, MatchResponse } from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
export const SERVER_API_URL = process.env.BACKEND_URL || API_URL;

type FetchOptions = RequestInit & { token?: string };

export async function apiFetch<T>(path: string, options: FetchOptions = {}): Promise<T> {
  const base = typeof window === "undefined" ? SERVER_API_URL : API_URL;
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "application/json");
  if (options.token) headers.set("Authorization", `Bearer ${options.token}`);

  const response = await fetch(`${base}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export async function getTodayMatches(): Promise<MatchResponse> {
  return apiFetch<MatchResponse>("/api/v1/partidos/hoy").catch(() => ({
    total: demoMatches.length,
    partidos: demoMatches,
  }));
}

export async function getUpcomingMatches(): Promise<MatchResponse> {
  return apiFetch<MatchResponse>("/api/v1/partidos/proximos?dias=7").catch(() => ({
    total: demoMatches.length,
    partidos: demoMatches,
  }));
}

export const demoMatches: Match[] = [
  {
    fixture_id: "demo-ars-che",
    liga: "Premier League",
    fecha: "2026-04-30",
    hora: "14:00",
    local: "Arsenal",
    visitante: "Chelsea",
    pl: 0.56,
    pe: 0.24,
    pv: 0.2,
    over25: 0.58,
    btts: 0.52,
    confianza: "alta",
    ev_max: 0.052,
  },
  {
    fixture_id: "demo-bar-atm",
    liga: "La Liga",
    fecha: "2026-04-30",
    hora: "16:00",
    local: "Barcelona",
    visitante: "Atletico Madrid",
    pl: 0.49,
    pe: 0.27,
    pv: 0.24,
    over25: 0.54,
    btts: 0.5,
    confianza: "media",
    ev_max: 0.034,
  },
  {
    fixture_id: "demo-ali-u",
    liga: "Liga 1 Peru",
    fecha: "2026-04-30",
    hora: "20:00",
    local: "Alianza Lima",
    visitante: "Universitario",
    pl: 0.41,
    pe: 0.31,
    pv: 0.28,
    over25: 0.43,
    btts: 0.46,
    confianza: "media",
    ev_max: 0.041,
  },
];
