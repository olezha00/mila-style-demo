"""Админка (web/admin/): настройки полей совпадают с файлами контента и словарями сайта."""
import json
import re
from pathlib import Path

import pytest
import yaml

from translate import TERMS, UI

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
    photo_fields = names(field(fields, "photos")["fields"])
    spec_fields = names(field(fields, "specs")["fields"])
    for path in (CONTENT / "catalog" / "products").glob("*.json"):
        record = read(path)
        assert set(record) == names(fields), path.name
        assert all(set(photo) == photo_fields for photo in record["photos"]), path.name
        assert all(set(spec) == spec_fields for spec in record["specs"]), path.name


def test_product_choices_match_dictionaries():
    """Варианты в выпадающих списках — ровно те, для которых на сайте есть подписи на трёх языках."""
    fields = collection("products")["fields"]
    photo = field(fields, "photos")["fields"]
    assert options(field(photo, "view")) == set(UI["ru"]["photo_views"]) - {"scheme"}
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


def test_media_paths_match_build():
    """Картинки из админки сохраняются как /media/..., сборка копирует content/images в media/."""
    assert CONFIG["media_folder"] == "content/images"
    assert CONFIG["public_folder"] == "/media"


def test_admin_page_is_safe():
    html = (ADMIN / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S)
    assert len(scripts) == 1
    attrs, body = scripts[0]
    assert body.strip() == ""  # без встроенного кода
    # Версия закреплена, файл проверяется по хешу: подменённый на CDN код не запустится
    assert re.search(r'src="https://unpkg\.com/@sveltia/cms@\d+\.\d+\.\d+/dist/sveltia-cms\.js"', attrs)
    assert re.search(r'integrity="sha384-[A-Za-z0-9+/=]{64}"', attrs)
    assert 'crossorigin="anonymous"' in attrs
    csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)[1]
    assert "'unsafe-eval'" not in csp
    # Скрипты только из пакетов, которые подгружает сама CMS, а не любой пакет с unpkg
    assert "script-src 'self' https://unpkg.com/@sveltia/ https://unpkg.com/@shikijs/ https://unpkg.com/@sindresorhus/;" in csp
    assert "object-src 'none'" in csp and "base-uri 'none'" in csp
    assert '<meta name="robots" content="noindex">' in html
