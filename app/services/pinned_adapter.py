"""requests adapter that pins each connection to an IP vetted at connection time (SSRF)."""

import socket
from collections.abc import Callable

from requests.adapters import HTTPAdapter
from urllib3 import connection as urllib3_connection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.util.connection import create_connection

from app.services import url_safety

AllowedHosts = Callable[[], frozenset[str]]


class BlockedConnectionError(OSError):
    """Connection refused by the SSRF guard (surfaces as requests.ConnectionError)."""


class _PinnedMixin:
    """Connect to the IP vetted at connection time, never to a fresh DNS answer."""

    allowed_hosts: AllowedHosts
    label: str

    def _new_conn(self) -> socket.socket:
        try:
            ip = url_safety.pick_connect_ip(
                self._dns_host, self.port, self.allowed_hosts(), self.label
            )
        except url_safety.UnsafeURLError as exc:
            raise BlockedConnectionError(f"Blocked: {exc}") from None
        if ip is None:
            return super()._new_conn()
        try:
            return create_connection(
                (ip, self.port),
                self.timeout,
                source_address=self.source_address,
                socket_options=self.socket_options,
            )
        except TimeoutError as exc:
            raise urllib3_connection.ConnectTimeoutError(
                self, f"Connection to {self.host} timed out. (connect timeout={self.timeout})"
            ) from exc
        except OSError as exc:
            raise urllib3_connection.NewConnectionError(
                self, f"Failed to establish a new connection: {exc}"
            ) from exc


class PinnedAdapter(HTTPAdapter):
    """HTTPAdapter whose urllib3 pools use IP-pinning connections (send() is untouched).
    `allowed_hosts` is called at connect time; those hosts connect by name."""

    def __init__(self, allowed_hosts: AllowedHosts, label: str = url_safety.WEBHOOK_LABEL):
        self._allowed_hosts = allowed_hosts
        self._label = label
        super().__init__()

    def _pool_class(self, base_pool: type, base_conn: type) -> type:
        attrs = {"allowed_hosts": staticmethod(self._allowed_hosts), "label": self._label}
        conn = type("Pinned" + base_conn.__name__, (_PinnedMixin, base_conn), attrs)
        return type("Pinned" + base_pool.__name__, (base_pool,), {"ConnectionCls": conn})

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": self._pool_class(HTTPConnectionPool, urllib3_connection.HTTPConnection),
            "https": self._pool_class(HTTPSConnectionPool, urllib3_connection.HTTPSConnection),
        }
