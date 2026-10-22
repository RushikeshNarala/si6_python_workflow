"""Bearer-token authentication for the Streamable HTTP MCP transport."""

from __future__ import annotations

import hmac

from starlette.types import ASGIApp, Receive, Scope, Send


class BearerTokenMiddleware:
    def __init__(self, app: ASGIApp, token: str):
        if not token or not token.isascii() or any(character.isspace() for character in token):
            raise ValueError("MCP_AUTH_TOKEN must be a non-empty ASCII token without whitespace")
        self.app = app
        self.token = token.encode("ascii")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        authorization_headers = [
            value for key, value in scope.get("headers", []) if key.lower() == b"authorization"
        ]
        if len(authorization_headers) == 1:
            scheme, separator, token = authorization_headers[0].partition(b" ")
            if (
                separator
                and scheme.lower() == b"bearer"
                and token
                and hmac.compare_digest(token, self.token)
            ):
                await self.app(scope, receive, send)
                return

        body = b'{"error":"unauthorized"}'
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"www-authenticate", b'Bearer realm="crm-mcp"'),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
