"""Данные каталога и их переводы.

Правило для тестов: настоящий контент (content/) правится в админке, поэтому на нём
проверяется только то, что админка не даёт нарушить, и то, что сборка проверяет сама
(иначе сохранённая в админке модель роняет пайплайн). Конкретное поведение — переводы,
галереи и т. п. — проверяется на тестовом контенте tests/fixtures/content.
"""
import re
from pathlib import Path

import pytest

import catalog
from build import CONTENT, catalog_rules
from translate import TERMS, UI, Translator, plural_index

CYRILLIC = re.compile(r"[а-яёА-ЯЁ]")
FIXTURE_CONTENT = Path(__file__).parent / "fixtures" / "content"


def products_of(categories):
    return [p for c in categories for p in c.products]


@pytest.fixture(scope="module")
def categories():
    """Настоящий каталог: только общие правила."""
    return catalog.load(CONTENT, catalog_rules())


@pytest.fixture(scope="module")
def fixture_categories():
    """Тестовый каталог: проверки конкретного поведения."""
    return catalog.load(FIXTURE_CONTENT, catalog_rules())


def test_catalog_is_not_empty(categories):
    assert categories


def test_colors_are_safe_hex(categories):
    for product in (p for c in categories for p in c.products):
        assert all(re.fullmatch(r"#[0-9a-f]{6}", color) for color in product.colors)


@pytest.mark.parametrize("lang", ["be", "en"])
def test_every_product_has_title(categories, lang):
    """Названия на трёх языках обязательны и в админке, и в сборке."""
    t = Translator(lang)
    for category in categories:
        assert t.category(category)
        assert all(t.title(product) for product in category.products)


def test_specs_are_translated_by_dictionary(fixture_categories):
    """Состав без ручного перевода переводится заменой терминов из словаря."""
    t = Translator("en")
    for product in products_of(fixture_categories):
        texts = [t.name(product), t.title(product)] + [t.spec_value(s) for s in product.specs]
        assert not any(CYRILLIC.search(text) for text in texts), (product.slug, texts)


def test_unknown_words_stay_untranslated():
    """Слово, которого нет в словаре, остаётся по-русски: админка это разрешает, сайт не падает."""
    spec = catalog.Spec("fabric", "хлопок, тест", {})
    assert Translator("en").spec_value(spec).endswith("тест")
    assert Translator("en").spec_value(catalog.Spec("fabric", "тест", {"en": "test"})) == "test"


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


def test_dictionaries_are_complete():
    for section in ("spec_labels", "protection"):
        for key, langs in TERMS[section].items():
            assert set(langs) == {"ru", "be", "en"}, (section, key)
    for key, langs in TERMS["terms"].items():
        assert {"be", "en"} <= set(langs), ("terms", key)
