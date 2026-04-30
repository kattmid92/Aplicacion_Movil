import { NextResponse } from "next/server";
import { getServerSession } from "next-auth";
import { authOptions } from "@/lib/auth";
import { SERVER_API_URL } from "@/lib/api";

export async function POST() {
  const session = await getServerSession(authOptions);
  const token = (session as any)?.accessToken;

  if (!token) {
    return NextResponse.json({ error: "auth_required" }, { status: 401 });
  }

  const response = await fetch(`${SERVER_API_URL}/api/v1/subscriptions/create`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ plan: "monthly" }),
  });

  const data = await response.json().catch(() => ({}));
  return NextResponse.json(data, { status: response.status });
}
