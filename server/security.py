"""Fail-closed network access and content-safe logging.

Without CUEPILOT_ACCESS_TOKEN only direct loopback connections are accepted.
Remote integrations must use TLS and an Authorization: Bearer header. Never put
credentials in URLs. Reverse proxies must preserve this access boundary.
"""
import ipaddress
import logging
import os
import secrets
from urllib.parse import urlsplit


class PrivateAccess:
    def __init__(self, app):
        self.app = app
        # SDK debug logs include prompts and authorization headers. Access logs
        # include attacker-supplied URLs; neither belongs in the journal.
        for name in ('openai', 'httpx', 'httpcore', 'uvicorn.access'):
            logger = logging.getLogger(name)
            logger.handlers = [logging.NullHandler()]
            logger.propagate = False
            logger.setLevel(logging.CRITICAL + 1)

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        # Uvicorn WebSocket INFO records can also contain full request URLs.
        logging.getLogger('uvicorn.error').setLevel(logging.WARNING)
        headers = dict(scope.get('headers', []))
        token = os.getenv('CUEPILOT_ACCESS_TOKEN', '')
        peer = (scope.get('client') or ('', 0))[0]
        try:
            local = ipaddress.ip_address(peer).is_loopback
        except ValueError:
            local = False
        host = headers.get(b'host', b'').decode('latin1')
        origin = headers.get(b'origin', b'').decode('latin1')
        # Reject cross-origin browser access, including drive-by WebSockets.
        same_origin = not origin or urlsplit(origin).netloc == host
        hostname = urlsplit('//' + host).hostname
        local_host = hostname in ('localhost', '127.0.0.1', '::1')
        # Tailscale Serve proxies from loopback and sets a non-forgeable login
        # header for tailnet users; accept only allow-listed identities.
        ts_users = {u.strip().lower() for u in
                    os.getenv('CUEPILOT_TAILSCALE_USERS', '').split(',') if u.strip()}
        ts_login = headers.get(b'tailscale-user-login', b'').decode('latin1').lower()
        try:
            ip = ipaddress.ip_address(peer)
            tailnet = ip in ipaddress.ip_network('100.64.0.0/10') or ip in ipaddress.ip_network('fd7a:115c:a1e0::/48')
        except ValueError:
            tailnet = False
        serve_peer = local or tailnet
        ts_ok = bool(ts_users) and serve_peer and same_origin and ts_login in ts_users
        allowed = ts_ok or same_origin and (
            secrets.compare_digest(headers.get(b'authorization', b''),
                                   ('Bearer ' + token).encode())
            if token else local and local_host and same_origin
        )
        if not allowed:
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            else:
                await send({'type': 'http.response.start', 'status': 403,
                            'headers': [(b'content-type', b'text/plain')]})
                await send({'type': 'http.response.body', 'body': b'Private service'})
            return
        await self.app(scope, receive, send)
