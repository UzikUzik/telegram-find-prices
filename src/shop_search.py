"""
Search products by name in the shops whose search page can be read, to track one without pasting its link.

- Coolblue: its search page lists the results as JSON-LD (ItemList of Products, with their price).
- Alternate: product boxes (<a class="productBox">) with the name, its variant (colour, storage) and the price.

Tweakers is left out: from a server it answers its search with a cookie-consent redirect. Accessories (cases,
screen protectors, chargers...) are dropped unless the query asks for one. Only our own search URLs are requested,
on the shops' hosts (shop_prices.get_page).
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import quote_plus

from shop_prices import (
    ShopPageError,
    _is_type,
    _JsonLdScripts,
    _nodes,
    _offer_price,
    clean_url,
    get_page,
    parse_price,
    shop_of,
)

log = logging.getLogger(__name__)

MAX_QUERY = 100
PER_SHOP = 4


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


class _AlternateBoxes(HTMLParser):
    """Alternate's result boxes: <a class="... productBox ..." href="/<brand>/<slug>/html/product/<id>"> holding
    div.product-name, span.product-name-sub (variant) and span.price."""

    _FIELDS = {"product-name": "name", "product-name-sub": "sub", "price": "price"}

    def __init__(self):
        super().__init__()
        self.boxes: list[dict] = []
        self._depth = 0  # Open tags inside the current box; 0 outside
        self._field: tuple[str, int] | None = None  # Field being read and the depth it started at

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if not self._depth:
            if tag == "a" and "productBox" in classes and "/html/product/" in (attrs.get("href") or ""):
                self.boxes.append({"href": attrs["href"], "name": "", "sub": "", "price": ""})
                self._depth = 1
            return
        self._depth += 1
        if self._field is None:
            field = next((f for c, f in self._FIELDS.items() if c in classes), None)
            if field:
                self._field = (field, self._depth)

    def handle_endtag(self, tag):
        if not self._depth:
            return
        if self._field and self._field[1] == self._depth:
            self._field = None
        self._depth -= 1

    def handle_data(self, data):
        if self._depth and self._field:
            self.boxes[-1][self._field[0]] += data


def _alternate(html: str) -> list[SearchResult]:
    parser = _AlternateBoxes()
    parser.feed(html)
    results = []
    for box in parser.boxes:
        url = clean_url("https://www.alternate.be" + box["href"] if box["href"].startswith("/") else box["href"])
        name, sub = " ".join(box["name"].split()), " ".join(box["sub"].split())
        if shop_of(url) != "Alternate" or not name:
            continue
        results.append(SearchResult("Alternate", f"{name}, {sub}" if sub else name, url, parse_price(box["price"])))
    return results


# Shop -> (search URL template, results parser)
SEARCHES = {
    "Coolblue": ("https://www.coolblue.be/nl/zoeken?query={q}", _coolblue),
    "Alternate": ("https://www.alternate.be/listing.xhtml?q={q}", _alternate),
}

# Words of accessory names, in Dutch, French and English
ACCESSORY_WORDS = {
    "case", "cases", "hoes", "hoesje", "hoesjes", "cover", "bookcase", "bumper", "sleeve", "skin", "etui", "coque",
    "screenprotector", "protector", "beschermglas", "glas", "glass", "folie", "film", "protection",
    "oplader", "lader", "charger", "chargeur", "kabel", "cable", "câble", "adapter", "adaptateur", "powerbank",
    "houder", "holder", "support", "standaard", "stand", "dock", "bandje", "strap", "bracelet", "tas", "bag", "stylus",
}


def is_accessory(query: str, name: str) -> bool:
    """Whether a result is an accessory the query did not ask for: "pixel 10a" is not looking for its case."""
    words = set(re.findall(r"\w+", name.lower())) & ACCESSORY_WORDS
    return bool(words - set(re.findall(r"\w+", query.lower())))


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
    """Each shop's PER_SHOP best results, no duplicate pages or accessories. Only the results matching the most query
    words are kept: "pixel 10a" drops the Pixel 10 Pro once a shop has the 10a. Search order holds on equal rank."""
    candidates = [r for r in results if not is_accessory(query, r.name)]
    best = max((relevance(query, r.name) for r in candidates), default=0.0)
    seen, kept, per_shop = set(), [], {}
    for result in sorted(candidates, key=lambda r: _rank(query, r)):
        if best == 0 or relevance(query, result.name) < best or result.url in seen:
            continue
        seen.add(result.url)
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
