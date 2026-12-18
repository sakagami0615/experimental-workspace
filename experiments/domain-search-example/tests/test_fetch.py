import httpx
import pytest

from fetch import FetchedPage, fetch_pages, is_public_ip


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("93.184.216.34", True),
        ("2606:2800:220:1:248:1893:25c8:1946", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("172.16.0.5", False),
        ("192.168.1.10", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("::1", False),
        ("fc00::1", False),
        ("fd12::1", False),
        ("fe80::1", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:169.254.169.254", False),
        ("not-an-ip", False),
    ],
)
def test_is_public_ip(address: str, expected: bool):
    assert is_public_ip(address) is expected


async def _public_resolver(hostname: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


async def test_fetch_pages_follows_allowed_redirects():
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if str(request.url) == "https://learn.microsoft.com/old":
            return httpx.Response(302, headers={"Location": "/new"})
        if str(request.url) == "https://learn.microsoft.com/new":
            return httpx.Response(
                301,
                headers={"Location": "https://docs.learn.microsoft.com/final"},
            )
        if str(request.url) == "https://docs.learn.microsoft.com/final":
            return httpx.Response(200, text="<html><body>Final content</body></html>")
        return httpx.Response(404)

    pages = await fetch_pages(
        ["https://learn.microsoft.com/old"],
        timeout_seconds=5.0,
        allowed_domains=["learn.microsoft.com"],
        resolver=_public_resolver,
        transport=httpx.MockTransport(handler),
    )

    assert pages == [
        FetchedPage(
            url="https://docs.learn.microsoft.com/final",
            html="<html><body>Final content</body></html>",
        )
    ]
    assert requested_urls == [
        "https://learn.microsoft.com/old",
        "https://learn.microsoft.com/new",
        "https://docs.learn.microsoft.com/final",
    ]


@pytest.mark.parametrize(
    "redirect_target",
    [
        "https://evil.example/steal",
        "http://searxng:8080/search?q=test",
        "http://host.docker.internal:11434/api/tags",
        "http://127.0.0.1:8000/health",
        "http://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
        "//evil.example/protocol-relative",
    ],
)
async def test_fetch_pages_blocks_disallowed_redirect_targets(redirect_target: str):
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(302, headers={"Location": redirect_target})

    pages = await fetch_pages(
        ["https://learn.microsoft.com/redirect"],
        timeout_seconds=5.0,
        allowed_domains=["learn.microsoft.com"],
        resolver=_public_resolver,
        transport=httpx.MockTransport(handler),
    )

    assert pages == []
    assert requested_urls == ["https://learn.microsoft.com/redirect"]


async def test_fetch_pages_blocks_private_dns_resolution():
    requested_urls: list[str] = []

    async def mixed_private_resolver(hostname: str, port: int) -> tuple[str, ...]:
        return ("93.184.216.34", "10.0.0.5")

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(200, text="<html>secret</html>")

    pages = await fetch_pages(
        ["https://learn.microsoft.com/internal"],
        timeout_seconds=5.0,
        allowed_domains=["learn.microsoft.com"],
        resolver=mixed_private_resolver,
        transport=httpx.MockTransport(handler),
    )

    assert pages == []
    assert requested_urls == []


async def test_fetch_pages_blocks_redirect_to_host_resolving_to_private_ip():
    requested_urls: list[str] = []

    async def per_host_resolver(hostname: str, port: int) -> tuple[str, ...]:
        if hostname == "internal.learn.microsoft.com":
            return ("127.0.0.1",)
        return ("93.184.216.34",)

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if str(request.url) == "https://learn.microsoft.com/start":
            return httpx.Response(
                302,
                headers={"Location": "https://internal.learn.microsoft.com/admin"},
            )
        return httpx.Response(200, text="<html>secret</html>")

    pages = await fetch_pages(
        ["https://learn.microsoft.com/start"],
        timeout_seconds=5.0,
        allowed_domains=["learn.microsoft.com"],
        resolver=per_host_resolver,
        transport=httpx.MockTransport(handler),
    )

    assert pages == []
    assert requested_urls == ["https://learn.microsoft.com/start"]


async def test_fetch_pages_enforces_max_redirects():
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        hop = len(requested_urls)
        return httpx.Response(302, headers={"Location": f"/hop-{hop}"})

    pages = await fetch_pages(
        ["https://learn.microsoft.com/hop-0"],
        timeout_seconds=5.0,
        allowed_domains=["learn.microsoft.com"],
        max_redirects=2,
        resolver=_public_resolver,
        transport=httpx.MockTransport(handler),
    )

    assert pages == []
    assert len(requested_urls) == 3


async def test_fetch_pages_rejects_oversized_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 2048)

    pages = await fetch_pages(
        ["https://learn.microsoft.com/large"],
        timeout_seconds=5.0,
        allowed_domains=["learn.microsoft.com"],
        max_response_bytes=1024,
        resolver=_public_resolver,
        transport=httpx.MockTransport(handler),
    )

    assert pages == []
