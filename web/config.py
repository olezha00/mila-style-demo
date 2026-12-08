"""Настройки сайта. Значения можно переопределить переменными окружения при сборке."""
import os
import re
from urllib.parse import urlparse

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

CONTACTS = {
    "email": "soligorsk.milastyle@gmail.com",
    "phones": [  # порядок совпадает с phone_roles в ui.json
        {"tel": "+375174235830", "display": "+375 (174) 23 58 30"},
        {"tel": "+375174235832", "display": "+375 (174) 23 58 32"},
        {"tel": "+375174235833", "display": "+375 (174) 23 58 33"},
    ],
    "fax": "+375 (174) 23 58 31",
    "unp": "690293215",
    "map_url": "https://www.openstreetmap.org/search?query=%D0%A1%D0%BE%D0%BB%D0%B8%D0%B3%D0%BE%D1%80%D1%81%D0%BA%2C%20%D1%83%D0%BB%D0%B8%D1%86%D0%B0%20%D0%93%D0%BE%D1%80%D1%8C%D0%BA%D0%BE%D0%B3%D0%BE%2C%2027",
}

# Витрина на главной: (категория, модель).
HERO = [("kurtki-uteplennye", "model-1396"), ("odezhda-dlya-personala-i-medicinskaya", "model-1781")]
WHOLESALE_IMAGE = ("kostyumy-rabochie", "model-1740")
FEATURED = [
    ("kurtki-uteplennye", "model-1396"),
    ("kostyumy-rabochie", "model-1740"),
    ("xalaty", "model-1269"),
    ("odezhda-dlya-personala-i-medicinskaya", "model-1781"),
    ("zhilety", "model-1462-a"),
    ("fartuki", "model-1249"),
    ("kostyumy-uteplennye", "model-1582"),
    ("golovnye-ubory", "model-1547"),
]
SIMILAR_COUNT = 4

# Модели, у которых фото других цветов перекрашиваются в браузере из фото основного
# цвета по маске ткани (файлы «*.mask.png» рядом с фото, см. tools/make_masks.py).
# Чтобы вернуть настоящие фото по цветам или схему, достаточно убрать модель из списка.
RECOLOR = {("kurtki-uteplennye", "model-1396")}
