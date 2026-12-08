"""
Tests for adding a product by name: the shops' search pages, the results kept, /add, ticking and tracking them.
"""

import json

import product_search
import shop_search
from models import Product, ShopLink
from shop_prices import ShopPageError, ShopPrice
from shop_search import SearchResult, best_results, is_accessory, relevance
from tests.fakes import button_event, conversation_event, registered_bot
from translations import t

COOLBLUE_PAGE = "<html><script type='application/ld+json'>" + json.dumps({
    "@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
        {"@type": "Product", "name": "BlueBuilt Google Pixel 10a Screenprotector Glas",
         "url": "https://www.coolblue.be/nl/product/1/screenprotector.html",
         "offers": {"@type": "Offer", "price": 19.99, "priceCurrency": "EUR"}},
        {"@type": "Product", "name": "Google Pixel 10a 128GB Zwart 5G",
         "url": "https://www.coolblue.be/nl/product/2/pixel-10a.html?ref=search",
         "offers": {"@type": "Offer", "price": 441, "priceCurrency": "EUR"}},
        {"@type": "Product", "name": "Elsewhere", "url": "https://evil.example/x"},
    ]}) + "</script></html>"
ALTERNATE_PAGE = """
<a href="/Google/Pixel-10a-smartphone/html/product/100191624" class="card productBox boxCounter">
  <div class="row"><div class="product-name font-weight-bold"><span>Google</span> Pixel 10a smartphone</div>
  <span class="product-name-sub">Donkergrijs | 128 GB | Android 16</span></div>
  <div class="price-section"><span class="price">€ 439,00</span></div></a>
<a href="/Google/Pixel-10a-smartphone/html/product/100191625" class="card productBox">
  <div class="product-name"><span>Google</span> Pixel 10a smartphone</div>
  <span class="product-name-sub">Donkergrijs | 256 GB</span><span class="price">€ 499,00</span></a>
<a href="/Just-in-Case/x/html/product/7" class="productBox"><div class="product-name">Just in Case Google Pixel 10a
  - Soft TPU Case telefoonhoesje</div><span class="price">€ 9,99</span></a>
<a href="/somewhere-else" class="productBox"><div class="product-name">Not a product</div></a>
"""

PIXEL_CB = "https://www.coolblue.be/nl/product/2/pixel-10a.html"
PIXEL_ALT = "https://www.alternate.be/Google/Pixel-10a-smartphone/html/product/100191624"
PIXEL_ALT_256 = "https://www.alternate.be/Google/Pixel-10a-smartphone/html/product/100191625"


def test_coolblue_results_from_json_ld():
    assert shop_search._coolblue(COOLBLUE_PAGE) == [
        SearchResult("Coolblue", "BlueBuilt Google Pixel 10a Screenprotector Glas",
                     "https://www.coolblue.be/nl/product/1/screenprotector.html", 19.99),
        SearchResult("Coolblue", "Google Pixel 10a 128GB Zwart 5G", PIXEL_CB, 441.0),
    ]


def test_alternate_results_with_variant_and_price():
    assert shop_search._alternate(ALTERNATE_PAGE) == [
        SearchResult("Alternate", "Google Pixel 10a smartphone, Donkergrijs | 128 GB | Android 16", PIXEL_ALT, 439.0),
        SearchResult("Alternate", "Google Pixel 10a smartphone, Donkergrijs | 256 GB", PIXEL_ALT_256, 499.0),
        SearchResult("Alternate", "Just in Case Google Pixel 10a - Soft TPU Case telefoonhoesje",
                     "https://www.alternate.be/Just-in-Case/x/html/product/7", 9.99),
    ]


def test_relevance():
    assert relevance("airpods pro 3", "Apple AirPods Pro 3") == 1
    assert relevance("airpods pro 3", "Apple AirPods 4") == 1 / 3
    assert relevance("", "x") == 0


def test_accessories_unless_asked_for():
    assert is_accessory("pixel 10a", "BlueBuilt Google Pixel 10a Screenprotector Glas")
    assert is_accessory("pixel 10a", "Just in Case Google Pixel 10a Soft TPU Case")
    assert not is_accessory("pixel 10a case", "Google Pixel 10a Case")
    assert not is_accessory("pixel 10a", "Google Pixel 10a 128GB Zwart")


def test_best_results_keeps_full_matches_without_accessories_or_duplicates():
    results = [SearchResult("Coolblue", "Google Pixel 10 Pro", "https://c/pro"),
               SearchResult("Coolblue", "Google Pixel 10a Case", "https://c/case"),
               SearchResult("Coolblue", "Google Pixel 10a 128GB", "https://c/a"),
               SearchResult("Coolblue", "Google Pixel 10a 128GB", "https://c/a")]
    results += [SearchResult("Alternate", f"Google Pixel 10a {gb} GB", f"https://a/{gb}") for gb in (64, 128, 256, 512, 1)]

    assert [r.url for r in best_results("pixel 10a", results)] == [
        "https://c/a", "https://a/64", "https://a/128", "https://a/256", "https://a/512"]


async def test_search_reports_failed_shops(monkeypatch):
    def get_page(url):
        if "alternate" in url:
            raise ShopPageError("HTTP 403 (blocked by the shop)")
        return COOLBLUE_PAGE

    monkeypatch.setattr(shop_search, "get_page", get_page)

    results, failed = await shop_search.search("  google   pixel 10a ")

    assert failed == ["Alternate"]
    assert [r.url for r in results] == [PIXEL_CB]


RESULTS = [SearchResult("Alternate", "Google Pixel 10a smartphone, 128 GB", PIXEL_ALT, 439.0),
           SearchResult("Alternate", "Google Pixel 10a smartphone, 256 GB", PIXEL_ALT_256, 499.0),
           SearchResult("Coolblue", "Google Pixel 10a 128GB Zwart 5G", PIXEL_CB, 441.0),
           SearchResult("Coolblue", "Pixel 10 <b>", "https://www.coolblue.be/nl/product/3/x.html", None)]


def _fake_search(monkeypatch, results, failed=()):
    async def search(query):
        return list(results), list(failed)

    monkeypatch.setattr(product_search, "search", search)


def _fake_pages(monkeypatch, failing=()):
    async def fetch(url):
        if url in failing:
            raise ShopPageError("HTTP 403")
        result = next(r for r in RESULTS if r.url == url)
        return ShopPrice(result.shop, url, result.name, result.price - 1, "EUR", available=True)

    monkeypatch.setattr(product_search, "fetch_price", fetch)


async def test_add_lists_every_result_with_its_price_matching_ones_ticked(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, RESULTS, ["Krëfel"])
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event([])

    await bot.bot_client.dispatch("/add google pixel 10a", event)

    assert event.replies[0] == t("search_searching", "en", query="google pixel 10a", shops="Coolblue, Alternate")
    lines = event.replies[1].splitlines()
    assert lines[1] == f'1. <b>€439.00</b> Alternate: <a href="{PIXEL_ALT}">Google Pixel 10a smartphone, 128 GB</a>'
    assert lines[4] == '4. <b>€?</b> Coolblue: <a href="https://www.coolblue.be/nl/product/3/x.html">Pixel 10 &lt;b&gt;</a>'
    assert lines[5] == t("search_failed_shops", "en", shops="Krëfel")
    assert event.reply_buttons[1] == ["sel:0", "sel:1", "sel:2", "sel:3", "trk"]
    assert bot.product_search._searches[1].ticked == {0, 1, 2}


async def test_add_without_results(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, [])
    bot = registered_bot(monkeypatch, db_session_factory)
    event = conversation_event(["nothing like it"])

    await bot.bot_client.dispatch("/add", event)

    assert event.replies[-1] == t("search_none", "en", query="nothing like it")


async def test_tick_and_untick(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, RESULTS)
    bot = registered_bot(monkeypatch, db_session_factory)
    await bot.bot_client.dispatch("/add google pixel 10a", conversation_event([]))

    press = button_event("sel:1", user_id=1)
    await bot.bot_client.press(press)
    await bot.bot_client.press(button_event("sel:3", user_id=1))

    assert bot.product_search._searches[1].ticked == {0, 2, 3}
    assert press.edits == [(None, ["sel:0", "sel:1", "sel:2", "sel:3", "trk"])]


async def test_track_ticked_as_one_product_with_one_target(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, RESULTS)
    _fake_pages(monkeypatch, failing={PIXEL_ALT_256})
    bot = registered_bot(monkeypatch, db_session_factory)
    await bot.bot_client.dispatch("/add Google Pixel 10A", conversation_event([]))
    track = button_event("trk", answers=["350"], user_id=1)

    await bot.bot_client.press(track)

    assert track.replies[1] == t("add_ask_price", "en", price=438.0, shop="Alternate")
    assert track.replies[2] == (
        t("add_active", "en", product="google pixel 10a", count=2, shops="Alternate €438.00, Coolblue €440.00",
          target="≤350.00") + "\n" + t("add_failed_pages", "en", shops="Alternate"))
    with db_session_factory() as session:
        [product] = session.query(Product).all()
        assert (product.name, product.target_price) == ("google pixel 10a", 350.0)
        assert {link.url: link.last_price for link in session.query(ShopLink)} == {PIXEL_ALT: 438.0, PIXEL_CB: 440.0}
    assert 1 not in bot.product_search._searches


async def test_track_adds_to_the_product_of_the_same_name(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, RESULTS)
    _fake_pages(monkeypatch)
    bot = registered_bot(monkeypatch, db_session_factory)
    for answer in ("350", "/skip"):
        await bot.bot_client.dispatch("/add google pixel 10a", conversation_event([]))
        await bot.bot_client.press(button_event("trk", answers=[answer], user_id=1))

    with db_session_factory() as session:
        [product] = session.query(Product).all()
        assert product.target_price is None
        assert session.query(ShopLink).count() == 3


async def test_track_with_nothing_ticked_is_refused(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, RESULTS[3:])
    bot = registered_bot(monkeypatch, db_session_factory)
    await bot.bot_client.dispatch("/add google pixel 10a", conversation_event([]))
    track = button_event("trk", user_id=1)

    await bot.bot_client.press(track)

    assert track.answers == [t("search_none_ticked", "en")]


async def test_buttons_without_a_search_are_refused(monkeypatch, db_session_factory):
    bot = registered_bot(monkeypatch, db_session_factory)
    press = button_event("sel:0", user_id=1)

    await bot.bot_client.press(press)

    assert press.answers == [t("search_expired", "en")]


async def test_add_by_name_button_asks_the_name(monkeypatch, db_session_factory):
    _fake_search(monkeypatch, [])
    bot = registered_bot(monkeypatch, db_session_factory)
    event = button_event("search", answers=["airpods"], user_id=1)

    await bot.bot_client.press(event)

    assert event.replies == [t("add_ask_name", "en"),
                             t("search_searching", "en", query="airpods", shops="Coolblue, Alternate"),
                             t("search_none", "en", query="airpods")]
