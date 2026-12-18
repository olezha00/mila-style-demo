"""Настройки сайта. Значения можно переопределить переменными окружения при сборке."""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

CONTENT = Path(__file__).resolve().parent.parent / "content"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"\+\d{7,15}")
MAP_URL = re.compile(r"https://[\w.-]+/[\w./?&=%+-]*")

# Полный адрес сайта без завершающего слеша: нужен для canonical, hreflang и sitemap.
SITE_URL = os.environ.get("SITE_URL", "https://olezha00.github.io/mila-style-demo").rstrip("/")
# Простой https-адрес: значение попадает в canonical, hreflang и sitemap.xml.
SAFE_URL = re.compile(r"https://[\w.-]+(/[\w./-]*)?")
if not SAFE_URL.fullmatch(SITE_URL):
    raise ValueError("SITE_URL должен быть адресом вида https://example.com/path")
# Путь сайта от корня домена, например «/mila-style-demo/». Используется страницей 404.
BASE_PATH = (urlparse(SITE_URL).path.rstrip("/") + "/") or "/"

# Адрес обработчика формы (например, Formspree). Пусто — заявка уходит письмом через почтовую программу.
FORM_ENDPOINT = os.environ.get("FORM_ENDPOINT", "").strip()
# Адрес попадает в Content-Security-Policy, поэтому принимаем только простой https-URL.
if FORM_ENDPOINT and not SAFE_URL.fullmatch(FORM_ENDPOINT):
    raise ValueError("FORM_ENDPOINT должен быть адресом вида https://example.com/path")

# Пока сайт демонстрационный, просим поисковики его не индексировать.
INDEXABLE = os.environ.get("INDEXABLE", "").lower() in ("1", "true", "yes")

LANGS = ["ru", "be", "en"]
LANG_LABELS = {"ru": "RU", "be": "BY", "en": "EN"}
DEFAULT_LANG = "ru"


def load_contacts(path=CONTENT / "contacts.json"):
    """Контакты из content/contacts.json (правятся в админке). Значения попадают в ссылки
    tel:, mailto: и на карту, поэтому формат проверяем строго."""
    contacts = json.loads(path.read_text(encoding="utf-8"))
    checks = [("email", contacts["email"], EMAIL), ("map_url", contacts["map_url"], MAP_URL)]
    checks += [("phones: tel", phone["tel"], PHONE) for phone in contacts["phones"]]
    for name, value, pattern in checks:
        if not isinstance(value, str) or not pattern.fullmatch(value):
            raise ValueError(f"{path}: неверное значение поля «{name}»: {value!r}")
    if not contacts["phones"]:
        raise ValueError(f"{path}: нужен хотя бы один телефон")
    return contacts


CONTACTS = load_contacts()

SIMILAR_COUNT = 4
