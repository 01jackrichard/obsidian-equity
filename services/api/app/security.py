"""Bound request memory and redact submitted secrets from validation responses."""
from fastapi.responses import JSONResponse

MAX_BODY_BYTES = 8 * 1024 * 1024
SECURITY_HEADERS = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY'}

class BodyLimitMiddleware:
    def __init__(self, app, max_bytes=MAX_BODY_BYTES):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] in {'GET', 'HEAD', 'OPTIONS'}:
            return await self.app(scope, receive, send)
        length = dict(scope['headers']).get(b'content-length')
        if length and (not length.isdigit() or int(length) > self.max_bytes):
            return await JSONResponse({'detail': 'Request body exceeds 8 MiB.'}, 413, headers=SECURITY_HEADERS)(scope, receive, send)
        chunks, size = [], 0
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                return
            data = message.get('body', b'')
            size += len(data)
            if size > self.max_bytes:
                return await JSONResponse({'detail': 'Request body exceeds 8 MiB.'}, 413, headers=SECURITY_HEADERS)(scope, receive, send)
            chunks.append(data)
            if not message.get('more_body', False):
                break
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type': 'http.request', 'body': b''.join(chunks), 'more_body': False}
            return await receive()
        await self.app(scope, replay, send)

async def validation_error(request, exc):
    # Pydantic input and ctx can contain passwords, tokens or broker credentials.
    errors = [{'loc': error['loc'], 'type': error['type'], 'msg': 'Invalid value'} for error in exc.errors()]
    return JSONResponse({'detail': errors}, status_code=422, headers=SECURITY_HEADERS)
