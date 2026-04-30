export type Role = "free" | "pro" | "admin";

export type Match = {
  id?: string;
  fixture_id?: string;
  liga?: string;
  pais?: string;
  fecha?: string;
  hora?: string;
  local?: string;
  visitante?: string;
  estado?: string;
  minuto?: string;
  pl?: number;
  pe?: number;
  pv?: number;
  over25?: number;
  btts?: number;
  confianza?: string;
  cuota_local?: number;
  cuota_empate?: number;
  cuota_visitante?: number;
  ev_local?: number;
  ev_empate?: number;
  ev_visitante?: number;
  ev_max?: number;
  top_scores?: Array<{ score: string; prob: number }>;
};

export type MatchResponse = {
  total: number;
  total_disponible?: number;
  partidos: Match[];
};

export type Plan = {
  role: Role;
  label: string;
  limit: string;
};
