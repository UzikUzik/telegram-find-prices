"""
Tests for reading prices from shop product pages (JSON-LD) and for the shop URL allowlist.
"""

import io
import json

import pytest

import shop_prices
from shop_prices import (
    ShopPageError,
    extract_price,
    fetch_price,
    first_shop_url,
    parse_price,
    shop_of,
)


def page(*blocks) -> str:
    scripts = "".join(f'<script type="application/ld+json">{json.dumps(b)}</script>' for b in blocks)
    return f"<html><head>{scripts}</head><body>x</body></html>"


@pytest.mark.parametrize(("value", "expected"), [
    (211, 211.0), (214.9, 214.9), ("249.00", 249.0), ("1.299,00", 1299.0), ("1,299.00", 1299.0),
    ("211,-", 211.0), ("€ 19,99", 19.99), ("1.299", 1.299), ("0", None), ("", None), (None, None), (True, None),
])
def test_parse_price(value, expected):
    assert parse_price(value) == expected


def test_offer_price():
    html = page({"@context": "https://schema.org", "@type": "Product", "name": "Apple AirPods Pro 3",
                 "offers": {"@type": "Offer", "price": 211, "priceCurrency": "EUR"}})

    found = extract_price(html, "Coolblue", "https://www.coolblue.be/nl/product/1/x.html")

    assert (found.name, found.price, found.currency, found.offer_count) == ("Apple AirPods Pro 3", 211.0, "EUR", None)


def test_strikethrough_price_is_ignored():
    # As Coolblue publishes a discount
    html = page({"@type": "Product", "name": "AirPods", "offers": {
        "@type": "Offer", "price": 211, "priceSpecification": [
            {"@type": "UnitPriceSpecification", "priceType": "https://schema.org/StrikethroughPrice", "price": 243}]}})

    assert extract_price(html, "Coolblue", "u").price == 211.0


def test_only_strikethrough_price_is_no_price():
    html = page({"@type": "Product", "name": "AirPods", "offers": {
        "@type": "Offer", "priceSpecification": {"priceType": "https://schema.org/StrikethroughPrice", "price": 243}}})

    with pytest.raises(ShopPageError):
        extract_price(html, "Coolblue", "u")


def test_nested_add_on_offers_are_ignored():
    # As MediaMarkt publishes its insurances, inside a BuyAction
    html = page({"@type": "BuyAction", "object": {"@type": "Product", "name": "AirPods", "offers": {
        "@type": "Offer", "price": 211, "priceCurrency": "EUR",
        "shippingDetails": {"shippingRate": {"@type": "MonetaryAmount", "value": 0}},
        "addOn": [{"@type": "Offer", "name": "Omnium+", "price": 3.99}]}}})

    assert extract_price(html, "MediaMarkt", "u").price == 211.0


def test_aggregate_offer_takes_low_price():
    html = page({"@type": "Product", "name": "Apple AirPods Pro 3 Wit",
                 "offers": {"@type": "AggregateOffer", "lowPrice": "209.5", "highPrice": "279", "offerCount": 28,
                            "priceCurrency": "EUR"}})

    found = extract_price(html, "Tweakers", "https://tweakers.net/pricewatch/1/x.html")

    assert (found.price, found.offer_count) == (209.5, 28)


def test_product_in_graph_after_other_blocks():
    html = page({"@type": "BreadcrumbList", "itemListElement": []},
                {"@graph": [{"@type": "Organization", "name": "Shop"},
                            {"@type": ["Product"], "name": "TV", "offers": [
                                {"@type": "Offer", "price": "599.00"}, {"@type": "Offer", "price": "549.00"}]}]})

    assert extract_price(html, "Krëfel", "u").price == 549.0


def test_price_in_price_specification():
    html = page({"@type": "Product", "name": "TV", "offers": {"@type": "Offer",
                 "priceSpecification": {"@type": "UnitPriceSpecification", "price": 499}}})

    assert extract_price(html, "MediaMarkt", "u").price == 499.0


@pytest.mark.parametrize("html", [
    "<html></html>",
    page({"@type": "Product", "name": "TV"}),
    page({"@type": "Product", "name": "TV", "offers": {"@type": "Offer", "price": "0"}}),
    '<script type="application/ld+json">{not json</script>',
])
def test_no_price(html):
    with pytest.raises(ShopPageError, match="no price"):
        extract_price(html, "Coolblue", "u")


@pytest.mark.parametrize(("url", "shop"), [
    ("https://www.coolblue.be/nl/product/1/x.html", "Coolblue"),
    ("https://coolblue.be/x", "Coolblue"),
    ("https://www.krefel.be/nl/p/33004820-airpods-pro-3", "Krëfel"),
    ("https://tweakers.net/pricewatch/1/x.html", "Tweakers"),
    ("http://www.coolblue.be/x", None),  # https only
    ("https://www.coolblue.be:8443/x", None),
    ("https://evilcoolblue.be/x", None),
    ("https://coolblue.be.evil.com/x", None),
    ("https://www.bol.com/be/nl/p/x/1/", None),
    ("ftp://coolblue.be/x", None),
])
def test_shop_of(url, shop):
    assert shop_of(url) == shop


def test_first_shop_url_drops_tracking_and_skips_other_links():
    text = "look https://example.com/a and https://www.Coolblue.be/nl/product/1/x.html?utm_source=x#reviews)."

    assert first_shop_url(text) == "https://www.coolblue.be/nl/product/1/x.html"
    assert first_shop_url("airpods") is None


async def test_redirect_outside_shops_is_not_followed(monkeypatch):
    from urllib.error import HTTPError

    requested = []

    def open_(request, timeout):
        requested.append(request.full_url)
        raise HTTPError(request.full_url, 302, "Found", {"Location": "http://169.254.169.254/latest"}, io.BytesIO())

    monkeypatch.setattr(shop_prices._opener, "open", open_)

    with pytest.raises(ShopPageError, match="outside"):
        await fetch_price("https://www.coolblue.be/x")
    assert requested == ["https://www.coolblue.be/x"]


async def test_blocked_page(monkeypatch):
    from urllib.error import HTTPError

    def open_(request, timeout):
        raise HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO())

    monkeypatch.setattr(shop_prices._opener, "open", open_)

    with pytest.raises(ShopPageError, match="HTTP 403 \\(blocked"):
        await fetch_price("https://www.coolblue.be/x")


async def test_unsupported_shop_is_never_requested(monkeypatch):
    monkeypatch.setattr(shop_prices, "get_page", lambda url: pytest.fail("requested"))

    with pytest.raises(ShopPageError, match="not a supported shop"):
        await fetch_price("https://www.bol.com/be/nl/p/x/1/")


async def test_error_page_is_logged(monkeypatch, caplog):
    from email.message import Message
    from urllib.error import HTTPError

    headers = Message()
    headers["Server"] = "AkamaiGHost"

    def open_(request, timeout):
        body = io.BytesIO(b"<html><head><title>Oops</title></head><body>Something went wrong</body></html>")
        raise HTTPError(request.full_url, 500, "Internal Server Error", headers, body)

    monkeypatch.setattr(shop_prices._opener, "open", open_)

    with pytest.raises(ShopPageError, match="HTTP 500"):
        await fetch_price("https://www.krefel.be/nl/p/1-x")
    assert "HTTP 500, server=AkamaiGHost, title='Oops'" in caplog.text
    assert "Something went wrong" in caplog.text
