import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

from allowlist import is_allowed_url

DEFAULT_MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})

HostResolver = Callable[[str, int], Awaitable[Sequence[str]]]


@dataclass(frozen=True)
class FetchedPage:
    """Fetched HTML for a URL."""

    url: str
    html: str


def is_public_ip(address: str) -> bool:
    """Return whether an IP address is globally routable and non-private."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    return (
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


async def resolve_host_ips(hostname: str, port: int) -> tuple[str, ...]:
    """Resolve a hostname to unique IP strings without blocking the event loop."""
    loop = asyncio.get_running_loop()
    addrinfos = await loop.getaddrinfo(
        hostname,
        port,
        family=socket.AF_UNSPEC,
        type=socket.SOCK_STREAM,
    )
    return tuple(dict.fromkeys(str(sockaddr[0]) for *_, sockaddr in addrinfos))


async def _is_safe_target(
    url: str,
    allowed_domains: Sequence[str],
    resolver: HostResolver,
) -> bool:
    """Validate that a URL is allowlisted and resolves exclusively to public IPs."""
    if not is_allowed_url(url, allowed_domains):
        return False

    parsed = urlparse(url)
    hostname = parsed.hostname
    if not hostname:
        return False

    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return False

    try:
        resolved_ips = await resolver(hostname, port)
    except OSError:
        return False

    if not resolved_ips:
        return False

    return all(is_public_ip(ip) for ip in resolved_ips)


async def _fetch_single_page(
    client: httpx.AsyncClient,
    url: str,
    allowed_domains: Sequence[str],
    *,
    max_redirects: int,
    max_response_bytes: int,
    resolver: HostResolver,
) -> FetchedPage | None:
    """Fetch a single URL with per-hop allowlist and public-IP validation."""
    current_url = url
    for hop in range(max_redirects + 1):
        if not await _is_safe_target(current_url, allowed_domains, resolver):
            return None

        async with client.stream("GET", current_url) as response:
            if response.status_code in REDIRECT_STATUS_CODES:
                location = response.headers.get("location")
                if not location or hop >= max_redirects:
                    return None
                current_url = urljoin(current_url, location)
                continue

            if not (200 <= response.status_code < 300):
                return None

            chunks: list[bytes] = []
            total_bytes = 0
            async for chunk in response.aiter_bytes():
                total_bytes += len(chunk)
                if total_bytes > max_response_bytes:
                    return None
                chunks.append(chunk)

            encoding = response.charset_encoding or "utf-8"
            raw_body = b"".join(chunks)
            try:
                html = raw_body.decode(encoding, errors="replace")
            except LookupError:
                html = raw_body.decode("utf-8", errors="replace")
            return FetchedPage(url=current_url, html=html)

    return None


async def fetch_pages(
    urls: Sequence[str],
    timeout_seconds: float,
    allowed_domains: Iterable[str],
    *,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    max_response_bytes: int = MAX_RESPONSE_BYTES,
    resolver: HostResolver = resolve_host_ips,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[FetchedPage]:
    """Fetch allowlisted pages concurrently with strict redirect and IP validation."""
    allowed_domain_tuple = tuple(allowed_domains)
    async with httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=False,
        headers={"User-Agent": "domain-search-example/0.1"},
        transport=transport,
    ) as client:
        tasks = [
            _fetch_single_page(
                client,
                url,
                allowed_domain_tuple,
                max_redirects=max_redirects,
                max_response_bytes=max_response_bytes,
                resolver=resolver,
            )
            for url in urls
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    pages: list[FetchedPage] = []
    for result in results:
        if isinstance(result, Exception) or result is None:
            continue
        pages.append(result)
    return pages
