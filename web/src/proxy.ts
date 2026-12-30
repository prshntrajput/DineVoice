import { type NextRequest, NextResponse } from "next/server";

/**
 * Tells the browser what a page may load and run (Content Security Policy).
 *
 * React already shows customers' words as text and never as HTML. This is the second wall: even if
 * a foreign script got into a page, the browser would not run it. Only scripts with the secret
 * number (nonce) of this one answer may run, and every answer has a new one.
 */
export function proxy(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  const policy = contentPolicy(nonce);

  // Next.js reads the number from here and puts it on its own scripts.
  const headers = new Headers(request.headers);
  headers.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

function contentPolicy(nonce: string): string {
  // React needs "eval" for its error messages, but only while we develop.
  const forDevelopment = process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : "";
  const audioOrigin = new URL(process.env.AUDIO_ORIGIN ?? "http://localhost:8333").origin;
  return [
    "default-src 'none'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${forDevelopment}`,
    "style-src 'self' 'unsafe-inline'", // the charts set colors and sizes on their elements
    "font-src 'self'",
    "img-src 'self' data:",
    "connect-src 'self'",
    // "blob:" is the recording that a customer hears again before sending it.
    `media-src 'self' blob: ${audioOrigin}`,
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export const config = {
  // The files of Next.js itself and the API need no policy, because they are not pages.
  matcher: "/((?!api/|_next/static/|_next/image|favicon.ico).*)",
};
