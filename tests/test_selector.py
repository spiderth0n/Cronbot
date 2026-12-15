import pytest

from cronbot.selector import SelectorError, parse_html, select, select_first_text

HTML = """
<html><body>
<h1 class="title big" id="main">Hello <b>World</b></h1>
<div class="card"><p class="price">$19.99</p><span data-sku="a1" title="x y">one</span></div>
<div class="card promo"><p class="price">$9.50</p><a href="/buy?id=7">Buy</a><br><img src="a.png"></div>
<script>var price = "$1";</script>
<ul><li>first<li>second</ul>
</body></html>
"""


def test_tag_class_id():
    assert select_first_text(HTML, "h1") == "Hello World"
    assert select_first_text(HTML, "#main") == "Hello World"
    assert select_first_text(HTML, "h1.big.title") == "Hello World"
    assert select_first_text(HTML, ".missing") is None


def test_combinators():
    assert select_first_text(HTML, ".card .price") == "$19.99"
    assert select_first_text(HTML, ".promo > .price") == "$9.50"
    assert select_first_text(HTML, "body > .price") is None
    assert len(select(parse_html(HTML), "div p")) == 2


def test_attributes():
    assert select_first_text(HTML, "[data-sku=a1]") == "one"
    assert select_first_text(HTML, "span[title='x y']") == "one"
    assert select_first_text(HTML, "a[href^='/buy']", attribute="href") == "/buy?id=7"
    assert select_first_text(HTML, "a[href$='7']") == "Buy"
    assert select_first_text(HTML, "a[href*=buy]") == "Buy"
    assert select_first_text(HTML, "a", attribute="nope") is None


def test_void_and_script_handling():
    assert select_first_text(HTML, "img", attribute="src") == "a.png"
    assert select_first_text(HTML, "script") == ""
    assert select_first_text(HTML, "body") is not None and "var price" not in select_first_text(HTML, "body")


@pytest.mark.parametrize("bad", ["", "   ", "> p", "p >", "p!", "[", "#"])
def test_bad_selectors(bad):
    with pytest.raises(SelectorError):
        select(parse_html(HTML), bad)
