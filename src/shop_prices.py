"""
Shop product pages: read a product's name and price from the page of a supported shop.

Shops publish their products as schema.org JSON-LD (<script type="application/ld+json">): a Product whose
offers hold the price (Offer.price) or a range of offers (AggregateOffer.lowPrice, e.g. Tweakers' Pricewatch).

User URLs are untrusted: only https pages on the hosts of SHOPS are requested, every redirect hop included.
"""

import asyncio
import json
import logging
import re
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit

log = logging.getLogger(__name__)

# Registrable domain -> name shown to users
SHOPS = {
    "coolblue.be": "Coolblue",
    "mediamarkt.be": "MediaMarkt",
    "krefel.be": "Krëfel",
    "vandenborre.be": "Vanden Borre",
    "alternate.be": "Alternate",
    "tweakers.net": "Tweakers",
}

MAX_HOPS = 3
_TIMEOUT = 20  # seconds per request
_MAX_BYTES = 5 * 1024 * 1024
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "nl-BE,nl;q=0.9,en;q=0.8",
}
_URL_RE = re.compile(r"https?://[^\s<>\"']+")


class ShopPageError(Exception):
    """The page could not be read: blocked, not found, or no price on it. str() is safe to log."""


@dataclass(frozen=True)
class ShopPrice:
    shop: str
    url: str
    name: str | None
    price: float
    currency: str | None
    offer_count: int | None = None  # Aggregated offers (Tweakers): how many shops sell it
    available: bool | None = None  # In stock; None when the page doesn't say


def shop_of(url: str) -> str | None:
    """The shop name of an https URL on a supported shop's host (or a subdomain of it), else None."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.port not in (None, 443):
        return None
    for domain, name in SHOPS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


def clean_url(url: str) -> str:
    """The URL without query string and fragment: tracking parameters stay out of the DB and the logs."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, "", ""))


def first_shop_url(text: str) -> str | None:
    """The first URL of a supported shop in a user's text, cleaned."""
    for match in _URL_RE.finditer(text or ""):
        url = match.group(0).rstrip(").,;!?")
        if shop_of(url):
            return clean_url(url)
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def get_page(url: str) -> str:
    """The page's HTML, following redirects only within supported shops."""
    for _ in range(MAX_HOPS + 1):
        if not shop_of(url):
            raise ShopPageError("redirected outside the supported shops")
        request = urllib.request.Request(url, headers=_HEADERS)
        try:
            with _opener.open(request, timeout=_TIMEOUT) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                return response.read(_MAX_BYTES).decode(charset, errors="replace")
        except HTTPError as e:
            if e.code not in (301, 302, 303, 307, 308):
                _log_error_page(url, e)
            e.close()
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                url = urljoin(url, e.headers["Location"])
                continue
            raise ShopPageError(f"HTTP {e.code}" + (" (blocked by the shop)" if e.code in (403, 429) else "")) from None
        except (URLError, TimeoutError, OSError) as e:
            raise ShopPageError(f"connection failed: {type(e).__name__}") from None
    raise ShopPageError("too many redirects")


def _log_error_page(url: str, error: HTTPError) -> None:
    """Log what the shop answered with an error status, to tell its own error page from a bot block."""
    try:
        body = error.read(2000).decode("utf-8", errors="replace")
    except OSError:
        body = ""
    title = re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
    log.warning("Shop page %s: HTTP %s, server=%s, title=%r, body starts %r", url, error.code,
                error.headers.get("Server") if error.headers else None,
                title.group(1).strip()[:120] if title else None, " ".join(body.split())[:300])


class _JsonLdScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks: list[str] = []
        self._inside = False

    def handle_starttag(self, tag, attrs):
        if tag == "script" and (dict(attrs).get("type") or "").lower() == "application/ld+json":
            self._inside = True
            self.blocks.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self._inside = False

    def handle_data(self, data):
        if self._inside:
            self.blocks[-1] += data


def _nodes(data):
    """Every dict in a JSON-LD document, nested ones (@graph, lists) included."""
    if isinstance(data, dict):
        yield data
        for value in data.values():
            yield from _nodes(value)
    elif isinstance(data, list):
        for item in data:
            yield from _nodes(item)


def _is_type(node: dict, name: str) -> bool:
    types = node.get("@type")
    return name in (types if isinstance(types, list) else [types])


def parse_price(value) -> float | None:
    """A JSON-LD price: a number, or a string like "249.00", "1.299,00" or "211,-"."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    if not isinstance(value, str):
        return None
    text = re.sub(r"[^\d.,]", "", value).rstrip(".,")
    if not text:
        return None
    if "," in text and "." in text:
        # The last separator is the decimal one
        text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") else text.replace(",", "")
    elif "," in text:
        whole, _, decimals = text.rpartition(",")
        text = f"{whole.replace(',', '')}.{decimals}" if len(decimals) in (1, 2) else text.replace(",", "")
    try:
        price = float(text)
    except ValueError:
        return None
    return price if price > 0 else None


def _offer_price(offers) -> tuple[float | None, str | None, int | None]:
    """The lowest price among a Product's offers, with its currency and, for aggregated offers, their count."""
    best: tuple[float | None, str | None, int | None] = (None, None, None)
    # The Product's own offers only, not nested ones: MediaMarkt nests its insurance add-ons as Offers (addOn)
    for offer in offers if isinstance(offers, list) else [offers]:
        if not isinstance(offer, dict) or not (_is_type(offer, "Offer") or _is_type(offer, "AggregateOffer")):
            continue
        price = parse_price(offer.get("lowPrice")) if _is_type(offer, "AggregateOffer") else None
        if price is None:
            price = parse_price(offer.get("price"))
        if price is None:
            # Strikethrough and list prices are the old price, not the current one
            specs = [s for s in _nodes(offer.get("priceSpecification"))
                     if not re.search(r"Strikethrough|ListPrice|MSRP", str(s.get("priceType", "")), re.IGNORECASE)]
            price = next((p for s in specs if (p := parse_price(s.get("price")))), None)
        if price is not None and (best[0] is None or price < best[0]):
            count = offer.get("offerCount")
            best = (price, offer.get("priceCurrency"), int(count) if str(count or "").isdigit() else None)
    return best


_IN_STOCK = {"instock", "limitedavailability", "onlineonly", "instoreonly", "preorder", "presale"}
_OUT_OF_STOCK = {"outofstock", "soldout", "discontinued", "backorder"}


def availability(offers) -> bool | None:
    """Whether a Product's own offers say it can be bought: True if any is in stock, False if all that say are out
    of stock, None if none says. schema.org values may be full URLs ("https://schema.org/InStock")."""
    states = []
    for offer in offers if isinstance(offers, list) else [offers]:
        if isinstance(offer, dict) and isinstance(offer.get("availability"), str):
            value = offer["availability"].rstrip("/").rsplit("/", 1)[-1].lower()
            if value in _IN_STOCK:
                return True
            if value in _OUT_OF_STOCK:
                states.append(False)
    return False if states else None


def extract_price(html: str, shop: str, url: str) -> ShopPrice:
    """The product's name and lowest offered price from the page's JSON-LD."""
    parser = _JsonLdScripts()
    parser.feed(html)
    for block in parser.blocks:
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for node in _nodes(data):
            if not (_is_type(node, "Product") or _is_type(node, "ProductGroup")) or "offers" not in node:
                continue
            price, currency, count = _offer_price(node["offers"])
            if price is not None:
                name = node.get("name")
                return ShopPrice(shop, url, name.strip() if isinstance(name, str) else None, price, currency, count,
                                 availability(node["offers"]))
    raise ShopPageError("no price found on the page")


async def fetch_price(url: str) -> ShopPrice:
    """Read a supported shop's product page. Raises ShopPageError."""
    shop = shop_of(url)
    if not shop:
        raise ShopPageError("not a supported shop")
    html = await asyncio.to_thread(get_page, url)
    return extract_price(html, shop, url)
