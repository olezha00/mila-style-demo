"""Админка (web/admin/): настройки полей совпадают с файлами контента и словарями сайта."""
import json
import re
from pathlib import Path

import pytest
import yaml

import catalog
from translate import TERMS

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ROOT / "web" / "admin"
CONTENT = ROOT / "content"
CONFIG = yaml.safe_load((ADMIN / "config.yml").read_text(encoding="utf-8"))


def collection(name):
    return next(c for c in CONFIG["collections"] if c["name"] == name)


def file_entry(collection_name, name):
    return next(f for f in collection(collection_name)["files"] if f["name"] == name)


def field(fields, name):
    return next(f for f in fields if f["name"] == name)


def names(fields):
    return {f["name"] for f in fields}


def options(select):
    return {o["value"] for o in select["options"]}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def test_product_fields_match_files():
    """CMS сохраняет только описанные поля: поле, которого нет в настройках, пропало бы при сохранении."""
    fields = collection("products")["fields"]
    nested = {name: names(field(fields, name)["fields"]) for name in ("colors", "variants", "specs")}
    for path in (CONTENT / "catalog" / "products").glob("*.json"):
        record = read(path)
        assert set(record) == names(fields), path.name
        for name, item_fields in nested.items():
            assert all(set(item) == item_fields for item in record[name]), (path.name, name)


def test_product_choices_match_dictionaries():
    """Варианты в выпадающих списках — ровно те, для которых на сайте есть подписи на трёх языках."""
    fields = collection("products")["fields"]
    assert options(field(field(fields, "specs")["fields"], "key")) == set(TERMS["spec_labels"]) - {"regulations"}
    assert options(field(fields, "protection")) == set(TERMS["protection"])


def test_texts_fields_match_file():
    fields = file_entry("texts", "texts")["fields"]
    texts = read(CONTENT / "texts.json")
    assert set(texts) == set(CONFIG["i18n"]["locales"])
    for lang, values in texts.items():
        assert list(values) == [f["name"] for f in fields], lang  # и порядок, как пишет CMS
    assert all(f.get("i18n") for f in fields)


@pytest.mark.parametrize("name, path", [
    ("categories", "catalog/categories.json"),
    ("color_groups", "catalog/color-groups.json"),
    ("home", "home.json"),
    ("contacts", "contacts.json"),
    ("partners", "partners.json"),
])
def test_settings_fields_match_files(name, path):
    entry = file_entry("settings", name)
    assert entry["file"] == f"content/{path}"
    data = read(CONTENT / path)
    assert set(data) == names(entry["fields"])
    for top in entry["fields"]:
        if top["widget"] == "list" and "fields" in top:
            assert all(set(item) == names(top["fields"]) for item in data[top["name"]]), top["name"]


def test_variant_photo_limit():
    images = field(field(collection("products")["fields"], "variants")["fields"], "images")
    assert images["multiple"] and images["max"] == catalog.MAX_IMAGES


def test_media_paths_match_build():
    """Картинки из админки сохраняются как /media/..., сборка копирует content/images в media/."""
    assert CONFIG["media_folder"] == "content/images"
    assert CONFIG["public_folder"] == "/media"


def test_admin_page_is_safe():
    html = (ADMIN / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S)
    # CMS с unpkg, проверки перед сохранением и поле «Комбинация цветов»; встроенного кода нет
    assert [(attrs.split('src="')[1].split('"')[0], body.strip()) for attrs, body in scripts] == [
        ("https://unpkg.com/@sveltia/cms@5.11.0/dist/sveltia-cms.js", ""), ("checks.js", ""),
        ("color-combination.js", "")]
    attrs = scripts[0][0]
    # Версия закреплена, файл проверяется по хешу: подменённый на CDN код не запустится
    assert re.search(r'src="https://unpkg\.com/@sveltia/cms@\d+\.\d+\.\d+/dist/sveltia-cms\.js"', attrs)
    assert re.search(r'integrity="sha384-[A-Za-z0-9+/=]{64}"', attrs)
    assert 'crossorigin="anonymous"' in attrs
    csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)[1]
    assert "'unsafe-eval'" not in csp
    # Скрипты только из пакетов, которые подгружает сама CMS, а не любой пакет с unpkg
    assert "script-src 'self' https://unpkg.com/@sveltia/ https://unpkg.com/@shikijs/ https://unpkg.com/@sindresorhus/ https://unpkg.com/immutable@5.2.1/;" in csp
    assert "object-src 'none'" in csp and "base-uri 'none'" in csp
    assert '<meta name="robots" content="noindex">' in html


def test_color_combination_is_checked_by_script():
    """CMS хранит список цветов по элементам и с required считала бы поле пустым (ошибка при каждом выборе),
    поэтому полноту комбинации проверяет checks.js, а не флаг required."""
    combination = field(field(collection("products")["fields"], "variants")["fields"], "colors")
    assert combination["widget"] == "color_combination" and combination["required"] is False


def image_fields(fields):
    """Все поля-картинки, включая вложенные в списки."""
    for item in fields:
        if item.get("widget") == "image":
            yield item
        yield from image_fields(item.get("fields", []) + ([item["field"]] if "field" in item else []))


def test_image_formats_match_build():
    """Админка даёт загрузить только те форматы, которые принимает сборка: иначе картинка уронит пайплайн."""
    fields = [f for c in CONFIG["collections"] for f in image_fields(
        c.get("fields", []) + [x for file in c.get("files", []) for x in file["fields"]])]
    assert len(fields) == 3
    for item in fields:
        formats = [mime.removeprefix("image/") for mime in item["accept"].split(",")]
        assert "svg+xml" not in formats, item["name"]
        for extension in formats:
            assert catalog.MEDIA_PATH.fullmatch(f"/media/photo.{extension}"), (item["name"], extension)
