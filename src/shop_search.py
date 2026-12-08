"""
Search products by name in the shops whose search page can be read, to track one without pasting its link.

- Coolblue: its search page lists the results as JSON-LD (ItemList of Products, with their price).
- Alternate: product links (/<brand>/<slug>/html/product/<id>) in the page; the name comes from the slug.
- Tweakers Pricewatch: product links (/pricewatch/<id>/<slug>.html); the page's price is the lowest across shops.

Prices of Alternate and Tweakers results are read when one is picked. Only our own search URLs are requested, on
the shops' hosts (shop_prices.get_page).
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from urllib.parse import quote_plus, unquote

from shop_prices import (
    ShopPageError,
    _is_type,
    _JsonLdScripts,
    _nodes,
    _offer_price,
    clean_url,
    get_page,
    shop_of,
)

log = logging.getLogger(__name__)

MAX_QUERY = 100
PER_SHOP = 3


@dataclass(frozen=True)
class SearchResult:
    shop: str
    name: str
    url: str
    price: float | None = None


def _coolblue(html: str) -> list[SearchResult]:
    parser = _JsonLdScripts()
    parser.feed(html)
    results = []
    for block in parser.blocks:
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for node in _nodes(data):
            url, name = node.get("url"), node.get("name")
            if not (_is_type(node, "Product") and isinstance(url, str) and isinstance(name, str)):
                continue
            if shop_of(url) != "Coolblue":
                continue
            price = _offer_price(node.get("offers"))[0] if "offers" in node else None
            results.append(SearchResult("Coolblue", name.strip(), clean_url(url), price))
    return results


# Links may be relative or absolute
_ALTERNATE_LINK = re.compile(r'href="(?:https://www\.alternate\.be)?(/([^"/?#]+)/([^"/?#]+)/html/product/(\d+))[?#"]')
_TWEAKERS_LINK = re.compile(r'href="(?:https://tweakers\.net)?(/pricewatch/(\d+)/([a-z0-9-]+)\.html)[?#"]')


def _words(slug: str) -> str:
    return " ".join(unquote(slug).replace("-", " ").replace("_", " ").split())


def _alternate(html: str) -> list[SearchResult]:
    return [SearchResult("Alternate", f"{_words(brand)} {_words(slug)}", f"https://www.alternate.be{path}")
            for path, brand, slug, _ in _ALTERNATE_LINK.findall(html)]


def _tweakers(html: str) -> list[SearchResult]:
    return [SearchResult("Tweakers", _words(slug).capitalize(), f"https://tweakers.net{path}")
            for path, _, slug in _TWEAKERS_LINK.findall(html)]


# Shop -> (search URL template, results parser)
SEARCHES = {
    "Coolblue": ("https://www.coolblue.be/nl/zoeken?query={q}", _coolblue),
    "Alternate": ("https://www.alternate.be/listing.xhtml?q={q}", _alternate),
    "Tweakers": ("https://tweakers.net/pricewatch/zoeken/?keyword={q}", _tweakers),
}


def relevance(query: str, name: str) -> float:
    """Share of the query's words found in the name: "airpods pro 3" ranks the earbuds above their cases."""
    words = re.findall(r"\w+", query.lower())
    found = set(re.findall(r"\w+", name.lower()))
    return sum(word in found for word in words) / len(words) if words else 0.0


def _rank(query: str, result: SearchResult) -> tuple[float, int]:
    """Most query words first, then fewest other words: the product itself before its case ("... Case Black")."""
    words = set(re.findall(r"\w+", query.lower()))
    return -relevance(query, result.name), len(set(re.findall(r"\w+", result.name.lower())) - words)


def best_results(query: str, results: list[SearchResult]) -> list[SearchResult]:
    """Each shop's PER_SHOP most relevant results, no duplicate pages, kept in search order on equal rank."""
    seen, ranked = set(), []
    for result in sorted(results, key=lambda r: _rank(query, r)):
        if result.url not in seen and relevance(query, result.name) > 0:
            seen.add(result.url)
            ranked.append(result)
    per_shop: dict[str, int] = {}
    kept = []
    for result in ranked:
        per_shop[result.shop] = per_shop.get(result.shop, 0) + 1
        if per_shop[result.shop] <= PER_SHOP:
            kept.append(result)
    return kept


async def _search_shop(shop: str, query: str) -> list[SearchResult]:
    template, parse = SEARCHES[shop]
    html = await asyncio.to_thread(get_page, template.format(q=quote_plus(query)))
    return parse(html)


async def search(query: str) -> tuple[list[SearchResult], list[str]]:
    """The best results for a product name in every searchable shop, and the shops whose search failed."""
    query = " ".join(query.split())[:MAX_QUERY]
    answers = await asyncio.gather(*(_search_shop(shop, query) for shop in SEARCHES), return_exceptions=True)
    results, failed = [], []
    for shop, answer in zip(SEARCHES, answers, strict=True):
        if isinstance(answer, ShopPageError):
            log.warning("Search in %s failed: %s", shop, answer)
            failed.append(shop)
        elif isinstance(answer, BaseException):
            log.error("Search in %s failed", shop, exc_info=answer)
            failed.append(shop)
        else:
            log.info("Search in %s: %d results", shop, len(answer))
            results += answer
    return best_results(query, results), failed
