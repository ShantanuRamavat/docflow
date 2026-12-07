import { SignJWT } from "jose";
import { getToken } from "next-auth/jwt";
import { NextRequest, NextResponse } from "next/server";

// Backend-for-frontend proxy: the browser never talks to FastAPI directly. For each call we check the
// NextAuth session cookie, then sign a 5-minute JWT the API verifies with the shared API_JWT_SECRET.
const API_URL = process.env.API_URL ?? "http://localhost:8000";
const PASS_HEADERS = ["content-type", "content-disposition", "cache-control", "location"];

async function apiToken(email: string, name?: string | null) {
  const secret = new TextEncoder().encode(process.env.API_JWT_SECRET ?? "");
  return new SignJWT({ email, name: name ?? undefined })
    .setProtectedHeader({ alg: "HS256" })
    .setAudience("docflow-api")
    .setIssuedAt()
    .setExpirationTime("5m")
    .sign(secret);
}

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const session = await getToken({ req, secret: process.env.NEXTAUTH_SECRET });
  if (!session?.email) {
    return NextResponse.json({ detail: "Sign in required" }, { status: 401 });
  }
  const { path } = await ctx.params;
  const url = `${API_URL}/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const headers: Record<string, string> = {
    Authorization: `Bearer ${await apiToken(session.email, session.name)}`,
  };
  const contentType = req.headers.get("content-type");
  if (contentType) headers["content-type"] = contentType;
  const hasBody = !["GET", "HEAD"].includes(req.method);

  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: req.method,
      headers,
      body: hasBody ? await req.arrayBuffer() : undefined,
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ detail: "The DocFlow API is unreachable. Try again shortly." }, { status: 502 });
  }
  const out = new Headers();
  for (const h of PASS_HEADERS) {
    const v = upstream.headers.get(h);
    if (v) out.set(h, v);
  }
  return new NextResponse(upstream.body, { status: upstream.status, headers: out });
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };
