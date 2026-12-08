"""Read-only public web search and HTTPS extraction."""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from ipaddress import ip_address, ip_network
import json
import re
import socket
from typing import Protocol
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.config import settings

# Some platform and special-purpose addresses are classified as globally reachable.
_BLOCKED_NETWORKS = (ip_network("168.63.129.16/32"), ip_network("192.0.0.0/24"))


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str


class WebSearchProvider(Protocol):
    async def search(self, query: str, limit: int) -> list[SearchResult]: ...


class BraveSearch:
    async def search(self, query: str, limit: int) -> list[SearchResult]:
        endpoint = "https://api.search.brave.com/res/v1/web/search"
        headers = {"X-Subscription-Token": settings.BRAVE_SEARCH_API_KEY}
        params = {"q": " ".join(query.split()[:75])[:600], "count": limit}
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            async with client.stream("GET", endpoint, headers=headers, params=params) as response:
                response.raise_for_status()
                body = await _body(response, 256_000)
        rows = json.loads(body).get("web", {}).get("results", [])
        return [SearchResult(str(row.get("title", ""))[:250], row["url"]) for row in rows[:limit]
                if isinstance(row.get("url"), str)]


def web_provider() -> WebSearchProvider | None:
    return BraveSearch() if settings.WEB_SEARCH_PROVIDER == "brave" and settings.BRAVE_SEARCH_API_KEY else None


def public_url(raw: str):
    if len(raw) > 2000 or any(ord(char) <= 32 for char in raw) or "\\" in raw:
        raise ValueError("Invalid public URL.")
    parsed = urlsplit(raw)
    if (parsed.scheme.lower() != "https" or parsed.port not in (None, 443)
            or not parsed.hostname or parsed.username is not None or parsed.password is not None):
        raise ValueError("Only public HTTPS pages are supported.")
    host = parsed.hostname.removesuffix(".").encode("idna").decode("ascii")
    if len(host) > 253 or "%" in host:
        raise ValueError("Invalid public hostname.")
    # Reject IP literals, single-label names, and local address suffixes early.
    if "." not in host or ":" in host or host.endswith((".localhost", ".local", ".internal", ".home", ".onion")):
        raise ValueError("A public hostname is required.")
    try:
        ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("A public hostname is required.")
    return host, urlunsplit(("https", host, parsed.path or "/", parsed.query, ""))


async def _resolve_public(host: str) -> str:
    records = await asyncio.get_running_loop().getaddrinfo(
        host + ".", 443, family=socket.AF_INET, type=socket.SOCK_STREAM,
    )
    addresses = {ip_address(record[4][0]) for record in records}
    if not addresses or any(
        addr.version != 4 or not addr.is_global or addr.is_multicast or addr.is_reserved
        or any(addr in network for network in _BLOCKED_NETWORKS) for addr in addresses
    ):
        raise ValueError("The hostname does not resolve exclusively to public addresses.")
    return str(sorted(addresses, key=lambda addr: (addr.version, int(addr)))[0])


async def _body(response, limit, *, raw=False):
    data = bytearray()
    stream = response.aiter_raw if raw else response.aiter_bytes
    async for chunk in stream(chunk_size=8192):
        if len(data) + len(chunk) > limit:
            raise ValueError("The remote response exceeds the size limit.")
        data.extend(chunk)
    return bytes(data)


class PageText(HTMLParser):
    skipped = {"script", "style", "noscript", "template", "svg", "nav", "footer", "header", "form", "iframe", "head"}
    blocks = {"p", "h1", "h2", "h3", "h4", "li", "div", "section", "article", "br", "td", "tr"}

    def __init__(self):
        super().__init__()
        self.hidden = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.skipped:
            self.hidden.append(tag)
        elif not self.hidden and tag in self.blocks:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()
        elif not self.hidden and tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, text):
        if not self.hidden:
            self.parts.append(text)


def relevant_excerpt(text: str, query: str) -> str:
    terms = {word for word in re.findall(r"\w+", query.casefold()) if len(word) >= 4}
    paragraphs = [" ".join(segment.split()) for segment in text.splitlines()]
    parts = [part[i:i + 850] for part in paragraphs if len(part) >= 45 for i in range(0, len(part), 850)]
    if not parts:
        return " ".join(text.split())[:1600]
    ranked = sorted(enumerate(parts), key=lambda row: -len(terms & set(re.findall(r"\w+", row[1].casefold()))))
    return "\n\n".join(text for _, text in sorted(ranked[:2]))[:1600]


async def read_page(raw_url: str, query: str) -> tuple[str, str]:
    for _ in range(3):
        host, url = public_url(raw_url)
        ip = await _resolve_public(host)
        target = urlsplit(url)._replace(netloc=f"[{ip}]" if ":" in ip else ip).geturl()
        headers = {"Host": host, "Accept": "text/html, text/plain", "Accept-Encoding": "identity",
                   "User-Agent": "ALEX Research Reader"}
        async with httpx.AsyncClient(timeout=4, trust_env=False, follow_redirects=False) as client:
            # Connect to the validated address while verifying TLS for the original hostname.
            async with client.stream("GET", target, headers=headers, extensions={"sni_hostname": host}) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    raw_url = urljoin(url, response.headers["location"])
                    continue
                response.raise_for_status()
                kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
                encoding = response.headers.get("content-encoding", "identity").lower()
                if kind not in {"text/plain", "text/html"} or encoding != "identity":
                    raise ValueError("The reader supports uncompressed text and HTML.")
                body = (await _body(response, 300_000, raw=True)).decode("utf-8", errors="replace")
                if kind == "text/html":
                    parser = PageText()
                    parser.feed(body)
                    parser.close()
                    body = "".join(parser.parts)
                return url, relevant_excerpt(body.replace("\x00", ""), query)
    raise ValueError("The page exceeded the redirect limit.")


def web_evidence(title: str, url: str, text: str, identifier: str) -> dict:
    return {"source_type": "web", "chunk_id": identifier, "filename": title or url, "content": text,
            "url": url, "retrieved_at": datetime.now(timezone.utc).isoformat()}
