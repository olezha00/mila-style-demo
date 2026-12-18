"""Проверка файлов контента: всё, что приходит из админки, считается непроверенным вводом."""
import json

import pytest

import catalog
import config

RULES = {"views": {"front", "back"}, "spec_keys": {"fabric", "set"}, "protection": {"Тн"}}


def product(**changes):
    record = {
        "slug": "model-1", "category": "kurtki", "order": 10, "number": "1",
        "title_ru": "Куртка", "title_be": "Куртка", "title_en": "Jacket",
        "scheme": "/media/products/model-1.jpg",
        "colors": ["#FF0000"],
        "photos": [{"color": "#ff0000", "view": "front", "image": "/media/products/model-1.jpg"}],
        "specs": [{"key": "fabric", "value": "хлопок 100%", "value_be": "", "value_en": "cotton"}],
        "regulations": ["ТР ТС 019/2011"], "protection": ["Тн"], "logo_note": True,
    }
    record.update(changes)
    return record


def make_content(root, products, categories=None):
    """Маленький content/: одна картинка, категории и файлы моделей."""
    (root / "images" / "products").mkdir(parents=True)
    (root / "images" / "products" / "model-1.jpg").write_bytes(b"jpeg")
    (root / "catalog" / "products").mkdir(parents=True)
    categories = categories or [{"slug": "kurtki", "name_ru": "Куртки", "name_be": "Курткі", "name_en": "Jackets"}]
    (root / "catalog" / "categories.json").write_text(json.dumps({"categories": categories}), encoding="utf-8")
    for index, record in enumerate(products):
        (root / "catalog" / "products" / f"{index}.json").write_text(json.dumps(record), encoding="utf-8")
    return root


def test_valid_product(tmp_path):
    [category] = catalog.load(make_content(tmp_path, [product()]), RULES)
    item = category.products[0]
    assert item.colors == ["#ff0000"]  # цвет из админки приводится к нижнему регистру
    assert item.image == "products/model-1.jpg"
    assert item.photos[0].file == "products/model-1.jpg"
    assert item.specs[0].translations == {"en": "cotton"}  # пустой перевод — значит, переводит словарь
    assert item.titles == {"ru": "Куртка", "be": "Куртка", "en": "Jacket"}


def test_manual_spec_translation_wins():
    from translate import Translator
    spec = catalog.Spec("fabric", "хлопок 100%", {"en": "100% organic cotton"})
    assert Translator("en").spec_value(spec) == "100% organic cotton"
    assert Translator("be").spec_value(spec) == "бавоўна 100%"  # без ручного перевода — словарь


@pytest.mark.parametrize("changes", [
    {"scheme": "/media/../../web/build.py"},  # выход за папку картинок
    {"scheme": "/media/products/../model-1.jpg"},
    {"scheme": "/media/.hidden/model-1.jpg"},
    {"scheme": "/media/products/missing.jpg"},  # файла нет
    {"scheme": "javascript:alert(1)//.jpg"},
    {"scheme": "https://example.com/x.jpg"},
    {"scheme": "/media/products/model-1.html"},
    {"scheme": "/media/products/model-1.svg"},  # SVG может содержать скрипт
    {"slug": "../model-1"},
    {"slug": "Model 1"},
    {"category": "nope"},
    {"colors": ["red"]},
    {"colors": ["#ff0000", "#FF0000"]},  # повтор цвета
    {"photos": [{"color": "#00ff00", "view": "front", "image": "/media/products/model-1.jpg"}]},  # цвета нет в списке
    {"photos": [{"color": "#ff0000", "view": "top", "image": "/media/products/model-1.jpg"}]},
    {"specs": [{"key": "price", "value": "100"}]},
    {"specs": [{"key": "fabric", "value": ""}]},
    {"protection": ["XX"]},
    {"regulations": ["<b>ТР</b>"]},
    {"title_en": ""},
    {"title_ru": ["список"]},
    {"order": "10"},
])
def test_invalid_product_stops_build(tmp_path, changes):
    with pytest.raises(catalog.ContentError):
        catalog.load(make_content(tmp_path, [product(**changes)]), RULES)


def test_duplicate_slug_stops_build(tmp_path):
    with pytest.raises(catalog.ContentError):
        catalog.load(make_content(tmp_path, [product(), product()]), RULES)


def test_empty_category_is_hidden(tmp_path):
    categories = [{"slug": "kurtki", "name_ru": "Куртки", "name_be": "Курткі", "name_en": "Jackets"},
                  {"slug": "new", "name_ru": "Новая", "name_be": "Новая", "name_en": "New"}]
    loaded = catalog.load(make_content(tmp_path, [product()], categories), RULES)
    assert [c.slug for c in loaded] == ["kurtki"]


def test_products_follow_order(tmp_path):
    records = [product(slug="b", order=20), product(slug="a", order=30), product(slug="c", order=10)]
    [category] = catalog.load(make_content(tmp_path, records), RULES)
    assert [p.slug for p in category.products] == ["c", "b", "a"]


@pytest.mark.parametrize("field, value", [
    ("email", "a@b.by?bcc=x@y.z"),
    ("email", "<script>@x.by"),
    ("map_url", "javascript:alert(1)"),
    ("map_url", "http://example.com/"),
])
def test_invalid_contacts_stop_build(tmp_path, field, value):
    contacts = json.loads((config.CONTENT / "contacts.json").read_text(encoding="utf-8"))
    contacts[field] = value
    path = tmp_path / "contacts.json"
    path.write_text(json.dumps(contacts), encoding="utf-8")
    with pytest.raises(ValueError):
        config.load_contacts(path)


def test_invalid_phone_stops_build(tmp_path):
    contacts = json.loads((config.CONTENT / "contacts.json").read_text(encoding="utf-8"))
    contacts["phones"][0]["tel"] = "+375\" onclick=\"x"
    path = tmp_path / "contacts.json"
    path.write_text(json.dumps(contacts), encoding="utf-8")
    with pytest.raises(ValueError):
        config.load_contacts(path)



def texts_and_ui():
    import translate
    return translate.load_json(translate.TEXTS_FILE), translate.load_json(translate.I18N / "ui.json")


def test_texts_are_valid():
    import translate
    translate.check_texts(*texts_and_ui())


def missing_translation(texts):
    del texts["en"]["promo"]


def overrides_interface_label(texts):
    for values in texts.values():
        values["nav_home"] = "Главная"


def string_became_list(texts):
    texts["ru"]["promo"] = ["список"]


def list_became_string(texts):
    texts["ru"]["about_text"] = "строка"


@pytest.mark.parametrize("change", [missing_translation, overrides_interface_label,
                                    string_became_list, list_became_string])
def test_invalid_texts_stop_build(change):
    import translate
    texts, ui = texts_and_ui()
    change(texts)
    with pytest.raises(ValueError):
        translate.check_texts(texts, ui)
