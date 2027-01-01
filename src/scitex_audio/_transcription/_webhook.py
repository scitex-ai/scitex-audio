#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_webhook.py

"""Completion webhooks: POST a job's final status as JSON to a URL.

A webhook URL may come from a web caller, so by default it must resolve to
a public address. This keeps the server from being used to reach internal
hosts (SSRF). Hosts that trust their callers, such as a local CLI user, pass
``allow_private=True``. A delivery failure is recorded in the job status,
and the job itself is never failed because of it.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import socket
import urllib.error
import urllib.request
from urllib.parse import urlsplit

__all__ = ["validate_webhook_url", "post_webhook"]

TIMEOUT_S = 10


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(newurl, code, "webhook redirects are not followed",
                                     headers, fp)  # fmt: skip


def _connect_public(address, *args, **kwargs):
    """``socket.create_connection`` that keeps only a connection to a public address.

    The name was looked up once when the URL was checked and is looked up again
    here; whoever owns it can answer differently the second time. So the address
    that was reached decides, before anything is sent.
    """
    sock = socket.create_connection(address, *args, **kwargs)
    reached = sock.getpeername()[0]
    if not _is_public(reached):
        sock.close()
        raise OSError(f"webhook host {address[0]} led to a non-public address")
    return sock


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    return (getattr(ip, "ipv4_mapped", None) or ip).is_global


class _PublicHTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_public(http.client.HTTPConnection), req)


class _PublicHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_public(http.client.HTTPSConnection), req, context=self._context)


def _public(connection):
    def make(*args, **kwargs):
        made = connection(*args, **kwargs)
        made._create_connection = _connect_public
        return made

    return make


def validate_webhook_url(url: str, allow_private: bool = False) -> str:
    """Return ``url`` if it is an acceptable webhook target, else raise ValueError."""
    parts = urlsplit(str(url))
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("webhook must be an http(s) URL with a host")
    if parts.username or parts.password:
        raise ValueError("webhook URL must not embed credentials")
    if allow_private:
        return url
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise ValueError(f"webhook host does not resolve: {parts.hostname}") from e
    for info in infos:
        if not _is_public(info[4][0]):
            raise ValueError(f"webhook host {parts.hostname} resolves to a non-public address")
    return url


def post_webhook(url: str, payload: dict, allow_private: bool = False) -> str:
    """POST ``payload`` as JSON; return ``"ok (<status>)"`` or ``"failed: ..."``."""
    try:
        validate_webhook_url(url, allow_private)
        body = json.dumps({"event": "transcription.finished", "job": payload},
                          ensure_ascii=False).encode("utf-8")  # fmt: skip
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "application/json", "User-Agent": "scitex-audio"},
        )  # fmt: skip
        # No redirects: a 30x could point the request at an internal host.
        handlers = [_NoRedirect]
        if not allow_private:  # and no proxy: behind one, the address reached is the proxy's
            handlers += [urllib.request.ProxyHandler({}), _PublicHTTP, _PublicHTTPS]
        opener = urllib.request.build_opener(*handlers)
        with opener.open(req, timeout=TIMEOUT_S) as r:
            return f"ok ({r.status})"
    except (ValueError, urllib.error.URLError, OSError) as e:
        return f"failed: {e}"


# EOF
