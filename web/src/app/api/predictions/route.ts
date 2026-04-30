import { NextResponse } from "next/server";
import { SERVER_API_URL, demoMatches } from "@/lib/api";

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const tipo = searchParams.get("tipo") || "hoy";
  const path = tipo === "proximos" ? "/api/v1/partidos/proximos?dias=7" : "/api/v1/partidos/hoy";

  try {
    const response = await fetch(`${SERVER_API_URL}${path}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`backend ${response.status}`);
    return NextResponse.json(await response.json());
  } catch {
    return NextResponse.json({ total: demoMatches.length, partidos: demoMatches });
  }
}
