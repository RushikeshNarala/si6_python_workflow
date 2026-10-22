import unittest

from mcp_auth import BearerTokenMiddleware


class BearerTokenMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def _request(self, headers, scope_type="http"):
        called = False
        messages = []

        async def app(scope, receive, send):
            nonlocal called
            called = True

        async def send(message):
            messages.append(message)

        middleware = BearerTokenMiddleware(app, "test-token")
        await middleware({"type": scope_type, "headers": headers}, None, send)
        return called, messages

    async def test_accepts_matching_bearer_token(self):
        called, messages = await self._request([(b"authorization", b"Bearer test-token")])

        self.assertTrue(called)
        self.assertEqual(messages, [])

    async def test_rejects_missing_or_invalid_token(self):
        for headers in (
            [],
            [(b"authorization", b"Bearer wrong-token")],
            [(b"authorization", b"Basic test-token")],
            [(b"authorization", b"Bearer ")],
            [
                (b"authorization", b"Bearer test-token"),
                (b"authorization", b"Bearer test-token"),
            ],
        ):
            with self.subTest(headers=headers):
                called, messages = await self._request(headers)

                self.assertFalse(called)
                self.assertEqual(messages[0]["status"], 401)
                self.assertIn((b"www-authenticate", b'Bearer realm="crm-mcp"'), messages[0]["headers"])

    async def test_non_http_scopes_pass_through(self):
        called, messages = await self._request([], scope_type="lifespan")

        self.assertTrue(called)
        self.assertEqual(messages, [])

    def test_rejects_invalid_configured_token(self):
        async def app(scope, receive, send):
            return None

        for token in ("", "contains whitespace", "non-ascii-è"):
            with self.subTest(token=token):
                with self.assertRaisesRegex(ValueError, "MCP_AUTH_TOKEN"):
                    BearerTokenMiddleware(app, token)
