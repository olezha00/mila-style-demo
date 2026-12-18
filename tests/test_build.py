"""Сборка сайта целиком: число страниц, ссылки, экранирование, политика безопасности."""
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag, urlparse

import pytest

import config
from build import Site, relative


class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.scripts, self.inline_styles = [], [], 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for name in ("href", "src"):
            if attrs.get(name):
                self.links.append(attrs[name])
        if tag == "script":
            self.scripts.append(attrs.get("src"))
        if "style" in attrs:
            self.inline_styles += 1


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    site = Site(tmp_path_factory.mktemp("site") / "out")
    site.build()
    return site


def html_files(site):
    return sorted(site.out.rglob("*.html"))


def test_relative():
    assert relative("ru/", "static/a.css") == "../static/a.css"
    assert relative("ru/catalog/x/", "ru/") == "../../../ru/"
    assert relative("", "") == "./"


def test_page_count(site):
    per_lang = 1 + 1 + 15 + 176 + 5 + 1  # главная, каталог, категории, товары, страницы, поиск
    assert len(site.pages) == per_lang * len(config.LANGS)
    assert (site.out / "admin" / "index.html").is_file() and (site.out / "admin" / "config.yml").is_file()


def test_internal_links_resolve(site):
    missing = []
    for page in html_files(site):
        if page.name == "404.html":
            continue  # ссылки от корня домена, проверяются на опубликованном сайте
        collector = LinkCollector()
        collector.feed(page.read_text(encoding="utf-8"))
        for link in collector.links:
            parsed = urlparse(link)
            if parsed.scheme or link.startswith("#"):
                continue
            target = (page.parent / urldefrag(link).url.split("?")[0]).resolve()
            if target.is_dir():
                target = target / "index.html"
            if not target.exists():
                missing.append(f"{page.relative_to(site.out)} → {link}")
    assert not missing, missing[:10]


def test_no_inline_scripts_or_styles(site):
    """CSP запрещает встроенные скрипты и стили, поэтому их не должно быть в разметке."""
    for page in html_files(site):
        collector = LinkCollector()
        collector.feed(page.read_text(encoding="utf-8"))
        assert all(src for src in collector.scripts), page
        assert collector.inline_styles == 0, page


def test_csp_present(site):
    for page in html_files(site):
        assert "Content-Security-Policy" in page.read_text(encoding="utf-8"), page


def test_catalog_text_is_escaped(tmp_path, monkeypatch):
    """Текст из каталога не может стать разметкой: шаблоны экранируют всё автоматически."""
    import translate
    monkeypatch.setitem(translate.UI["ru"], "promo", '<script>alert(1)</script>')
    site = Site(tmp_path / "out")
    site.build()
    html = (site.out / "ru" / "index.html").read_text(encoding="utf-8")
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html


def test_demo_is_not_indexed(site):
    if config.INDEXABLE:
        pytest.skip("индексация включена")
    assert (site.out / "robots.txt").read_text() == "User-agent: *\nDisallow: /\n"


def test_unknown_protection_code_fails_build(monkeypatch):
    """Код защиты без записи в словаре не должен молча превращаться в пустую строку."""
    from translate import Translator
    with pytest.raises(KeyError):
        Translator("ru").protection("НЕИЗВЕСТНЫЙ")


def test_assets_are_versioned(site):
    """Стили и скрипт подключаются с ?v=<хеш>, чтобы после публикации не показывался старый кеш."""
    html = (site.out / "ru" / "index.html").read_text(encoding="utf-8")
    expected = site.version("static/css/site.css")
    assert f"static/css/site.css?v={expected}" in html
    assert "static/js/site.js?v=" in html


@pytest.mark.parametrize("lang", config.LANGS)
def test_search_index(site, lang):
    """В индексе поиска есть каждый товар, и все ссылки и картинки ведут на существующие файлы."""
    search_page = site.out / lang / "search"
    entries = json.loads((search_page / "index.json").read_text(encoding="utf-8"))
    assert len(entries) == sum(len(c.products) for c in site.categories)
    for entry in entries:
        assert (search_page / entry["url"] / "index.html").resolve().is_file()
        assert (search_page / entry["image"]).resolve().is_file()


def test_product_colors_by_group(site):
    """У модели 1396 две категории цветов. Открыта комбинация с фото: зелёная ткань, оранжевая отделка."""
    product = site.by_key[("kurtki-uteplennye", "model-1396")]
    assert [g.key for g in product.color_groups] == ["main", "trim"]
    assert site.selected_colors(product) == ["#006666", "#ff9933"]
    html = (site.out / "ru" / product.path / "index.html").read_text(encoding="utf-8")
    assert html.count('class="color-group"') == 2
    assert 'data-name="Основная ткань"' in html and 'data-name="Отделка"' in html
    assert html.count('aria-pressed="true"') == 2  # по одному цвету в каждой категории
    assert 'data-color="#ff9933" aria-pressed="true"' in html
    assert 'name="color" value="Основная ткань: #006666; Отделка: #ff9933"' in html


def test_card_shows_main_fabric_colors(site):
    """В карточке каталога — цвета первой категории: у модели 1396 одна зелёная ткань, без цветов отделки."""
    html = (site.out / "ru" / "catalog" / "kurtki-uteplennye" / "index.html").read_text(encoding="utf-8")
    card = html[html.index('kurtki-uteplennye/model-1396/"'):]
    card = card[:card.index("</a>")]
    assert card.count("<i class=") == 1 and "c-006666" in card


def test_product_gallery_by_combination(site):
    """Галерея на комбинацию с фото: 4 фото в порядке из админки и технический рисунок последним.
    Для трёх других комбинаций — галерея с техническим рисунком."""
    product = site.by_key[("kurtki-uteplennye", "model-1396")]
    [item] = site.gallery(product)
    assert item["variant"].key == "006666-ff9933"
    assert [p["kind"] for p in item["photos"]] == ["photo"] * 4 + ["scheme"]
    assert item["photos"][-1]["file"] == product.image
    html = (site.out / "ru" / product.path / "index.html").read_text(encoding="utf-8")
    assert html.count('class="gallery" data-colors="006666-ff9933">') == 1
    assert html.count('class="gallery" data-scheme hidden') == 1
    assert "Основная ткань: цвет 1 из 1, Отделка: цвет 2 из 3, фото 4" in html
    assert "Основная ткань: цвет 1 из 1, Отделка: цвет 2 из 3, технический рисунок" in html


# Товары, для которых загружены фото
PHOTO_MODELS = {
    ("kurtki-uteplennye", "model-1396"),
    ("odezhda-dlya-personala-i-medicinskaya", "model-1781"),
    ("odezhda-dlya-personala-i-medicinskaya", "model-1573"),
}


@pytest.mark.parametrize("slug", ["model-1781", "model-1573"])
def test_product_gallery_single_color(site, slug):
    """Одна категория цветов, фото только для белого; он и выбран при открытии страницы."""
    product = site.by_key[("odezhda-dlya-personala-i-medicinskaya", slug)]
    assert [item["variant"].colors for item in site.gallery(product)] == [("#ffffff",)]
    assert site.selected_colors(product) == ["#ffffff"]
    html = (site.out / "ru" / product.path / "index.html").read_text(encoding="utf-8")
    assert html.count('class="gallery" data-colors="ffffff">') == 1
    assert html.count('class="gallery" data-scheme hidden') == 1  # технический рисунок для остальных цветов
    white_number = product.colors.index("#ffffff") + 1
    assert f"Цвет: цвет {white_number} из {len(product.colors)}, фото 1" in html


def test_products_without_photos_keep_scheme(site):
    others = [p for c in site.categories for p in c.products if (c.slug, p.slug) not in PHOTO_MODELS]
    assert all(site.gallery(p) == [] for p in others)


def test_card_shows_first_photo(site):
    """Карточки товаров с фото показывают первое фото галереи, остальные товары — схему."""
    for key in PHOTO_MODELS:
        product = site.by_key[key]
        first_photo = site.gallery(product)[0]["photos"][0]["file"]
        assert site.cover(product) == first_photo
        html = (site.out / "ru" / "catalog" / product.category_slug / "index.html").read_text(encoding="utf-8")
        assert 'class="ph full-photo"' in html and first_photo in html
    others = [p for c in site.categories for p in c.products if (c.slug, p.slug) not in PHOTO_MODELS]
    assert all(site.cover(p) == p.image for p in others)
    search_page = site.out / "ru" / "search"
    entries = json.loads((search_page / "index.json").read_text(encoding="utf-8"))
    assert sum(entry["photo"] for entry in entries) == len(PHOTO_MODELS)


def test_gallery_script_uses_full_photo_class(site):
    """Переключение фото/схема в site.js включает тот же класс, что стоит в шаблоне товара."""
    script = (site.out / "static" / "js" / "site.js").read_text(encoding="utf-8")
    assert 'classList.toggle("full-photo"' in script
    assert 'toggle("photo"' not in script


def test_home_blocks_show_first_photo(site):
    """На главной панель и плитка «Куртки утеплённые» показывают первое фото модели 1396."""
    product = site.by_key[("kurtki-uteplennye", "model-1396")]
    first_photo = site.cover(product)
    html = (site.out / "ru" / "index.html").read_text(encoding="utf-8")
    assert '<section class="ph panel full-photo">' in html
    assert html.count(first_photo) >= 2  # панель первого экрана и плитка категории


def test_home_staff_panel_shows_model_1573(site):
    """Панель «Форма для персонала» на главной показывает первое фото модели 1573."""
    product = site.by_key[("odezhda-dlya-personala-i-medicinskaya", "model-1573")]
    html = (site.out / "ru" / "index.html").read_text(encoding="utf-8")
    hero = html[html.index('class="hero"'):html.index('class="chips')]
    assert site.cover(product) in hero
    assert "model-1781" not in hero


@pytest.mark.parametrize("lang", config.LANGS)
def test_home_starts_with_about_section(site, lang):
    """Блок о предприятии идёт первым на главной, перед панелями с товарами."""
    html = (site.out / lang / "index.html").read_text(encoding="utf-8")
    assert 0 < html.index('class="intro"') < html.index('class="hero"')
    assert "static/img/building-1200.jpg" in html
    assert (site.out / "static/img/building-720.jpg").exists()


@pytest.mark.parametrize("lang", config.LANGS)
def test_gallery_nav_buttons(site, lang):
    """Кнопки листания есть у каждой галереи с несколькими фото, подписаны на языке страницы
    и скрыты до запуска site.js. У товаров без фото кнопок нет."""
    ui = json.loads((Path(config.__file__).parent / "i18n" / "ui.json").read_text(encoding="utf-8"))[lang]
    product = site.by_key[("kurtki-uteplennye", "model-1396")]
    html = (site.out / lang / product.path / "index.html").read_text(encoding="utf-8")
    galleries = len(site.gallery(product))
    assert html.count(f'data-step="-1" aria-label="{ui["photo_prev"]}" hidden>') == galleries
    assert html.count(f'data-step="1" aria-label="{ui["photo_next"]}" hidden>') == galleries
    without_photos = next(p for c in site.categories for p in c.products if (c.slug, p.slug) not in PHOTO_MODELS)
    html = (site.out / lang / without_photos.path / "index.html").read_text(encoding="utf-8")
    assert 'class="gnav"' not in html
