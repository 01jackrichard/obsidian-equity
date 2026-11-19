import { NextRequest } from 'next/server';

export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

const HOP_BY_HOP_REQUEST_HEADERS = new Set([
  'host',
  'connection',
  'keep-alive',
  'proxy-authenticate',
  'proxy-authorization',
  'te',
  'trailers',
  'transfer-encoding',
  'upgrade',
  'content-length',
  'accept-encoding',
  'forwarded',
  'x-forwarded-for',
  'x-forwarded-host',
  'x-forwarded-proto',
  'x-real-ip',
]);

const HOP_BY_HOP_RESPONSE_HEADERS = new Set([
  'connection',
  'keep-alive',
  'proxy-authenticate',
  'proxy-authorization',
  'te',
  'trailers',
  'transfer-encoding',
  'upgrade',
  'content-length',
  'content-encoding',
  'set-cookie',
]);

function resolveApiBaseUrl(): string {
  return (process.env.API_INTERNAL_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
}

const MAX_BODY_BYTES = 8 * 1024 * 1024;
async function readBoundedBody(request: NextRequest): Promise<Uint8Array | undefined> {
  const length = request.headers.get('content-length');
  if (length !== null && (!/^\d+$/.test(length) || Number(length) > MAX_BODY_BYTES)) throw new Error('BODY_LIMIT');
  if (!request.body) return undefined;
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_BODY_BYTES) { await reader.cancel(); throw new Error('BODY_LIMIT'); }
      chunks.push(value);
    }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return bytes;
}

async function proxyRequest(request: NextRequest): Promise<Response> {
  const incomingUrl = new URL(request.url);
  const targetUrl = `${resolveApiBaseUrl()}${incomingUrl.pathname}${incomingUrl.search}`;

  const forwardHeaders = new Headers();
  const connectionHeaders = new Set((request.headers.get('connection') || '').toLowerCase().split(',').map(value => value.trim()));
  request.headers.forEach((value, key) => {
    if (!HOP_BY_HOP_REQUEST_HEADERS.has(key.toLowerCase()) && !connectionHeaders.has(key.toLowerCase())) {
      forwardHeaders.set(key, value);
    }
  });

  const hasBody = request.method !== 'GET' && request.method !== 'HEAD';
  let body: Uint8Array | undefined;
  try { body = hasBody ? await readBoundedBody(request) : undefined; }
  catch { return Response.json({ detail: 'Request body is invalid or exceeds 8 MiB.' }, { status: 413, headers: { 'Cache-Control': 'no-store' } }); }

  let upstream: Response;
  try {
    upstream = await fetch(targetUrl, {
      method: request.method,
      headers: forwardHeaders,
      body: body && body.byteLength > 0 ? body as BodyInit : undefined,
      signal: AbortSignal.timeout(30_000),
      redirect: 'manual',
      cache: 'no-store',
    });
  } catch {
    return Response.json(
      { detail: 'Upstream API service is unavailable.' },
      { status: 502, headers: { 'Cache-Control': 'no-store' } },
    );
  }

  const responseHeaders = new Headers();
  upstream.headers.forEach((value, key) => {
    if (!HOP_BY_HOP_RESPONSE_HEADERS.has(key.toLowerCase())) {
      responseHeaders.append(key, value);
    }
  });

  for (const cookie of upstream.headers.getSetCookie()) {
    responseHeaders.append('set-cookie', cookie);
  }

  responseHeaders.set('Cache-Control', 'no-store');
  const nullBodyStatus = upstream.status === 101 || upstream.status === 204 || upstream.status === 205 || upstream.status === 304;
  return new Response(request.method === 'HEAD' || nullBodyStatus ? null : upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export async function GET(request: NextRequest): Promise<Response> {
  return proxyRequest(request);
}

export async function POST(request: NextRequest): Promise<Response> {
  return proxyRequest(request);
}

export async function PUT(request: NextRequest): Promise<Response> {
  return proxyRequest(request);
}

export async function PATCH(request: NextRequest): Promise<Response> {
  return proxyRequest(request);
}

export async function DELETE(request: NextRequest): Promise<Response> {
  return proxyRequest(request);
}

export async function OPTIONS(request: NextRequest): Promise<Response> {
  return proxyRequest(request);
}

export async function HEAD(request: NextRequest): Promise<Response> {
  return proxyRequest(request);
}
