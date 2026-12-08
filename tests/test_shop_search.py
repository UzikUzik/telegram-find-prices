"""
Tests for adding a product by name: parsing the shops' search pages, ranking the results, /add and its buttons.
"""

import json

import bot_commands
import shop_search
from models import ShopLink
from shop_prices import ShopPageError, ShopPrice
from shop_search import SearchResult, best_results, relevance
from tests.fakes import button_event, conversation_event, registered_bot
from translations import t

COOLBLUE_PAGE = "<html><script type='application/ld+json'>" + json.dumps({
    "@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
        {"@type": "Product", "name": "BlueBuilt Apple AirPods Pro 3 Case Black",
         "url": "https://www.coolblue.be/nl/product/977265/bluebuilt-case.html",
         "offers": {"@type": "Offer", "price": 19.99, "priceCurrency": "EUR"}},
        {"@type": "Product", "name": "Apple AirPods Pro 3",
         "url": "https://www.coolblue.be/nl/product/970001/apple-airpods-pro-3.html?ref=search",
         "offers": {"@type": "Offer", "price": 229, "priceCurrency": "EUR"}},
        {"@type": "Product", "name": "Elsewhere", "url": "https://evil.example/x"},
    ]}) + "</script></html>"
ALTERNATE_PAGE = ('<a class="productBox" href="/Apple/AirPods-Pro-3-earbuds/html/product/100156619">x</a>'
                  '<a href="https://www.alternate.be/Apple/AirPods-Pro-3-earbuds/html/product/100156619?x=1">dup</a>')
TWEAKERS_PAGE = ('<a href="https://tweakers.net/pricewatch/2254416/apple-airpods-pro-3-wit.html">x</a>'
                 '<a href="/pricewatch/2254416/apple-airpods-pro-3-wit.html#detail-view:productreviews">r</a>')

AIRPODS = "https://www.coolblue.be/nl/product/970001/apple-airpods-pro-3.html"


def test_coolblue_results_from_json_ld():
    assert shop_search._coolblue(COOLBLUE_PAGE) == [
        SearchResult("Coolblue", "BlueBuilt Apple AirPods Pro 3 Case Black",
                     "https://www.coolblue.be/nl/product/977265/bluebuilt-case.html", 19.99),
        SearchResult("Coolblue", "Apple AirPods Pro 3", AIRPODS, 229.0),
    ]


def test_alternate_results_from_links():
    assert shop_search._alternate(ALTERNATE_PAGE)[0] == SearchResult(
        "Alternate", "Apple AirPods Pro 3 earbuds", "https://www.alternate.be/Apple/AirPods-Pro-3-earbuds/html/product/100156619")


def test_tweakers_results_from_links():
    assert set(shop_search._tweakers(TWEAKERS_PAGE)) == {SearchResult(
        "Tweakers", "Apple airpods pro 3 wit", "https://tweakers.net/pricewatch/2254416/apple-airpods-pro-3-wit.html")}


def test_relevance():
    assert relevance("airpods pro 3", "Apple AirPods Pro 3") == 1
    assert relevance("airpods pro 3", "Apple AirPods 4") == 1 / 3
    assert relevance("", "x") == 0


def test_best_results_keeps_relevant_unique_results_per_shop():
    results = [SearchResult("Coolblue", f"Case {c}", f"https://c/{c}") for c in "abcde"]
    results += [SearchResult("Coolblue", "AirPods Pro 3", "https://c/p"), SearchResult("Coolblue", "AirPods Pro 3",
                                                                                      "https://c/p"),
                SearchResult("Alternate", "Toaster", "https://a/t")]

    assert [r.url for r in best_results("airpods pro 3 case", results)] == ["https://c/p", "https://c/a", "https://c/b"]


async def test_search_reports_failed_shops(monkeypatch):
    pages = {"coolblue": COOLBLUE_PAGE, "alternate": ShopPageError("HTTP 403 (blocked by the shop)"),
             "tweakers": TWEAKERS_PAGE}

    def get_page(url):
        page = next(v for k, v in pages.items() if k in url)
        if isinstance(page, Exception):
            raise page
        return page

    monkeypatch.setattr(shop_search, "get_page", get_page)

    results, failed = await shop_search.search("  airpods   pro 3 ")

    assert failed == ["Alternate"]
    # The earbuds, then Tweakers' page, then the case: it has the most other words
    assert [r.url for r in results] == [AIRPODS, "https://tweakers.net/pricewatch/2254416/apple-airpods-pro-3-wit.html",
                                        "https://www.coolblue.be/nl/product/977265/bluebuilt-case.html"]


def _fake_search(monkeypatch, results, failed=()):
    async def search(query):
        return list(results), list(failed)

    monkeypatch.setattr(bot_commands, "search", search)


async def test_add_offers_results_as_buttons(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, [SearchResult("Coolblue", "Apple AirPods Pro 3", AIRPODS, 229.0)], ["Alternate"])
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event([])

    await bot.bot_client.dispatch("/add airpods pro 3", event)

    assert event.replies == [
        t("search_searching", "en", query="airpods pro 3"),
        t("search_results", "en", query="airpods pro 3") + "\n" + t("search_failed_shops", "en", shops="Alternate"),
    ]
    assert event.reply_buttons[1] == ["pick:0"]


async def test_add_without_results(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, [])
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event(["nothing like it"])

    await bot.bot_client.dispatch("/add", event)

    assert event.replies[-1] == t("search_none", "en", query="nothing like it")


async def test_picking_a_result_tracks_it(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, [SearchResult("Coolblue", "Apple AirPods Pro 3", AIRPODS, 229.0)])

    async def fetch(url):
        return ShopPrice("Coolblue", url, "Apple AirPods Pro 3", 229.0, "EUR")

    monkeypatch.setattr(bot_commands, "fetch_price", fetch)
    bot = registered_bot(monkeypatch, db_session_factory)
    await bot.bot_client.dispatch("/add airpods pro 3", conversation_event([]))
    pick = button_event("pick:0", answers=["/skip"], user_id=1)

    await bot.bot_client.press(pick)

    assert pick.replies[-1] == t("track_active", "en", product="apple airpods pro 3", shop="Coolblue", price=229.0,
                                 target=t("any_price", "en"))
    with db_session_factory() as session:
        assert [link.url for link in session.query(ShopLink)] == [AIRPODS]


async def test_picking_without_a_search_is_refused(monkeypatch, db_session_factory):
    bot = registered_bot(monkeypatch, db_session_factory)
    pick = button_event("pick:0", user_id=1)

    await bot.bot_client.press(pick)

    assert pick.answers == [t("search_expired", "en")]


async def test_add_by_name_button_asks_the_name(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, [])
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("search", answers=["airpods"], user_id=1)

    await bot.bot_client.press(event)

    assert event.replies == [t("add_ask_name", "en"), t("search_searching", "en", query="airpods"),
                             t("search_none", "en", query="airpods")]
