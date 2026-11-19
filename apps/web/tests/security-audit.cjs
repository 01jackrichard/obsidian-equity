const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ts = require('typescript');
function compile(file, globals) {
  const source = ts.transpileModule(fs.readFileSync(file, 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
  const context = { exports: {}, Request, Response, Headers, URL, Uint8Array, AbortSignal, Buffer, crypto: require('node:crypto').webcrypto, process: { env: { NODE_ENV: 'production' } }, ...globals };
  vm.runInNewContext(source, context); return context.exports;
}
(async () => {
  let forwarded, calls = 0;
  const api = compile('app/api/[[...path]]/route.ts', { fetch: async (url, options) => {
    calls++; forwarded = options;
    return new Response('ok', { headers: { 'Set-Cookie': 'hermes_session=fixture; HttpOnly; Secure', 'Cache-Control': 'public, max-age=600' } });
  } });
  const response = await api.POST(new Request('http://localhost/api/test', { method: 'POST', headers: { 'x-forwarded-for': '1.2.3.4', 'x-real-ip': '1.2.3.4', forwarded: 'for=1.2.3.4', connection: 'x-injected', 'x-injected': 'value', cookie: 'hermes_session=fixture', origin: 'http://localhost', 'x-csrf-token': 'fixture' }, body: '{"ok":true}' }));
  for (const header of ['x-forwarded-for', 'x-real-ip', 'forwarded', 'connection', 'x-injected']) assert.equal(forwarded.headers.has(header), false);
  assert.equal(forwarded.headers.get('cookie'), 'hermes_session=fixture');
  assert.equal(forwarded.headers.get('x-csrf-token'), 'fixture');
  assert.equal(Buffer.from(forwarded.body).toString(), '{"ok":true}');
  assert.equal(forwarded.redirect, 'manual'); assert.ok(forwarded.signal);
  assert.equal(response.headers.get('cache-control'), 'no-store'); assert.match(response.headers.get('set-cookie'), /HttpOnly/);
  const oversized = await api.POST(new Request('http://localhost/api/test', { method: 'POST', headers: { 'content-length': '8388609' }, body: 'x' }));
  assert.equal(oversized.status, 413); assert.equal(calls, 1);
  const streamed = await api.POST(new Request('http://localhost/api/test', { method: 'POST', body: new ReadableStream({ start(c) { c.enqueue(new Uint8Array(8 * 1024 * 1024)); c.enqueue(new Uint8Array(1)); c.close(); } }), duplex: 'half' }));
  assert.equal(streamed.status, 413); assert.equal(calls, 1);
  const failed = compile('app/api/[[...path]]/route.ts', { fetch: async () => { throw new Error('private-host-and-secret'); } });
  const unavailable = await failed.GET(new Request('http://localhost/api/test'));
  assert.equal(unavailable.status, 502); assert.ok(!(await unavailable.text()).includes('private-host'));
  let requestHeaders;
  const csp = compile('proxy.ts', { require: () => ({ NextResponse: { next({ request }) { requestHeaders = request.headers; return new Response(null); } } }) });
  const page1 = csp.proxy(new Request('http://localhost/', { headers: { 'x-nonce': 'attacker', 'Content-Security-Policy': 'attacker' } }));
  const policy1 = page1.headers.get('Content-Security-Policy');
  assert.ok(!policy1.includes('attacker') && !policy1.includes('unsafe-eval'));
  assert.match(policy1, /strict-dynamic/); assert.match(policy1, /frame-ancestors 'none'/);
  assert.equal(requestHeaders.get('Content-Security-Policy'), policy1);
  assert.notEqual(requestHeaders.get('x-nonce'), 'attacker');
  const page2 = csp.proxy(new Request('http://localhost/'));
  assert.notEqual(page2.headers.get('Content-Security-Policy'), policy1);
  console.log('PASS: spoofed/hop headers, auth forwarding, bounded streamed bodies, upstream error redaction, non-caching responses, fresh CSP nonces and production policy.');
})().catch(error => { console.error(error); process.exitCode = 1; });
