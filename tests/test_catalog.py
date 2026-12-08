"""Разбор и перевод данных каталога."""
import re

import pytest

import catalog
from build import CONTENT
from translate import TERMS, UI, Translator, plural_index

CYRILLIC = re.compile(r"[а-яёА-ЯЁ]")


@pytest.fixture(scope="module")
def categories():
    cats, _ = catalog.load(CONTENT)
    return cats


@pytest.mark.parametrize("raw, expected", [
    ("хлопок -51%, полиэфир -49%, плотность -210 г/м2,", "хлопок 51%, полиэфир 49%, плотность 210 г/м²"),
    ("полиэстер - 100 %", "полиэфир 100%"),
    ("хлопок - 50%, полиэфир - 50%,, плотность - ,", "хлопок 50%, полиэфир 50%"),
    ("винилискожа , толщина - 0,45 см", "винилискожа, толщина 0,45 см"),
    ("салфетка 40х80 - 1 шт", "салфетка 40×80 — 1 шт"),
])
def test_normalize_value(raw, expected):
    assert catalog.normalize_value(raw) == expected


def test_regulations_are_extracted(categories):
    product = next(p for c in categories for p in c.products if p.slug == "model-1396")
    assert product.regulations == ["ТР ТС 019/2011"]
    assert product.protection == ["Тн"]
    assert all("ТР ТС" not in s.value for s in product.specs)


def test_catalog_size(categories):
    assert len(categories) == 15
    assert sum(len(c.products) for c in categories) == 176


def test_colors_are_safe_hex(categories):
    for product in (p for c in categories for p in c.products):
        assert all(re.fullmatch(r"#[0-9a-f]{6}", color) for color in product.colors)


@pytest.mark.parametrize("lang", ["be", "en"])
def test_every_product_is_translated(categories, lang):
    t = Translator(lang)
    for category in categories:
        assert t.category(category)
        for product in category.products:
            assert product.title_key in TERMS["titles"], product.title_key
            if lang == "en":
                texts = [t.name(product), t.title(product)] + [t.spec_value(s.value) for s in product.specs]
                assert not any(CYRILLIC.search(text) for text in texts), (product.slug, texts)


def test_ui_languages_have_same_keys():
    keys = {lang: set(texts) for lang, texts in UI.items()}
    assert keys["ru"] == keys["be"] == keys["en"]


@pytest.mark.parametrize("lang", ["ru", "be", "en"])
def test_hero_texts_fit_one_line(lang):
    """На главной заголовок и подпись панелей в одну строку (white-space: nowrap),
    иначе фото в двух панелях разной высоты. Длины проверены в браузере от 901 px."""
    for n in (1, 2):
        assert len(UI[lang][f"hero{n}_title"]) <= 20
        assert len(UI[lang][f"hero{n}_text"]) <= 42


@pytest.mark.parametrize("lang, n, form", [
    ("ru", 1, 0), ("ru", 3, 1), ("ru", 5, 2), ("ru", 11, 2), ("ru", 21, 0), ("ru", 22, 1),
    ("be", 14, 2), ("en", 1, 0), ("en", 36, 1),
])
def test_plural(lang, n, form):
    assert plural_index(lang, n) == form


def test_every_protection_code_has_entry(categories):
    """Неизвестный код ронял бы сборку: у каждого кода должна быть запись на трёх языках (null — без расшифровки)."""
    codes = {code for c in categories for p in c.products for code in p.protection}
    for code in codes:
        assert set(TERMS["protection"][code]) == {"ru", "be", "en"}, code


def test_every_word_in_specs_has_term(categories):
    """После замены всех терминов в составе не остаётся русских слов, значит перевод на be и en полный."""
    terms = sorted(TERMS["terms"], key=len, reverse=True)
    for product in (p for c in categories for p in c.products):
        for spec in product.specs:
            rest = spec.value
            for term in terms:
                rest = re.sub(rf"(?<!\w){re.escape(term)}(?!\w)", "", rest)
            assert not CYRILLIC.search(rest), (product.slug, spec.value, rest)


def test_dictionaries_are_complete():
    for section in ("categories", "spec_labels", "protection"):
        for key, langs in TERMS[section].items():
            assert set(langs) == {"ru", "be", "en"}, (section, key)
    for section in ("titles", "terms"):
        for key, langs in TERMS[section].items():
            assert {"be", "en"} <= set(langs), (section, key)
