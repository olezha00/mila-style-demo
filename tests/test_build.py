"""Сборка сайта целиком: число страниц, ссылки, экранирование, политика безопасности.

Поведение страниц проверяется на неизменном тестовом контенте (tests/fixtures/content),
а не на настоящем: его правят в админке, и проверки не должны падать от новых моделей,
фото или цветов. Настоящий контент проверяется только на общие правила (real_site).
"""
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


FIXTURE_CONTENT = Path(__file__).parent / "fixtures" / "content"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """Сайт из тестового контента: куртка с двумя категориями цветов и фото одной комбинации,
    халат с фото только белого цвета, куртка и фартук без фото."""
    site = Site(tmp_path_factory.mktemp("site") / "out", content=FIXTURE_CONTENT)
    site.build()
    return site


@pytest.fixture(scope="module")
def real_site(tmp_path_factory):
    """Сайт из настоящего контента — для проверок, которые должны выполняться при любых правках."""
    site = Site(tmp_path_factory.mktemp("real") / "out")
    site.build()
    return site


def html_files(site):
    return sorted(site.out.rglob("*.html"))


def test_relative():
    assert relative("ru/", "static/a.css") == "../static/a.css"
    assert relative("ru/catalog/x/", "ru/") == "../../../ru/"
    assert relative("", "") == "./"


def test_page_count(real_site):
    site = real_site
    products = sum(len(c.products) for c in site.categories)
    per_lang = 1 + 1 + len(site.categories) + products + 5 + 1  # главная, каталог, категории, товары, страницы, поиск
    assert len(site.pages) == per_lang * len(config.LANGS)
    assert (site.out / "admin" / "index.html").is_file() and (site.out / "admin" / "config.yml").is_file()


@pytest.mark.parametrize("name", ["site", "real_site"])
def test_internal_links_resolve(name, request):
    site = request.getfixturevalue(name)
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


@pytest.mark.parametrize("name", ["site", "real_site"])
def test_no_inline_scripts_or_styles(name, request):
    """CSP запрещает встроенные скрипты и стили, поэтому их не должно быть в разметке."""
    site = request.getfixturevalue(name)
    for page in html_files(site):
        collector = LinkCollector()
        collector.feed(page.read_text(encoding="utf-8"))
        assert all(src for src in collector.scripts), page
        assert collector.inline_styles == 0, page


def test_csp_present(real_site):
    site = real_site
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
def test_search_index(real_site, lang):
    site = real_site
    """В индексе поиска есть каждый товар, и все ссылки и картинки ведут на существующие файлы."""
    search_page = site.out / lang / "search"
    entries = json.loads((search_page / "index.json").read_text(encoding="utf-8"))
    assert len(entries) == sum(len(c.products) for c in site.categories)
    for entry in entries:
        assert (search_page / entry["url"] / "index.html").resolve().is_file()
        assert (search_page / entry["image"]).resolve().is_file()


def test_product_colors_by_group(site):
    """Две категории цветов. Открыта комбинация с фото: зелёная ткань, оранжевая отделка."""
    product = site.by_key[("kurtki", "jacket")]
    assert [g.key for g in product.color_groups] == ["main", "trim"]
    assert site.selected_colors(product) == ["#006666", "#ff9933"]
    html = (site.out / "ru" / product.path / "index.html").read_text(encoding="utf-8")
    assert html.count('class="color-group"') == 2
    assert 'data-name="Основная ткань"' in html and 'data-name="Отделка"' in html
    assert html.count('aria-pressed="true"') == 2  # по одному цвету в каждой категории
    assert 'data-color="#ff9933" aria-pressed="true"' in html
    assert 'name="color" value="Основная ткань: #006666; Отделка: #ff9933"' in html


def test_card_shows_main_fabric_colors(site):
    """В карточке каталога — цвета первой категории (основной ткани), без цветов отделки."""
    html = (site.out / "ru" / "catalog" / "kurtki" / "index.html").read_text(encoding="utf-8")
    card = html[html.index('kurtki/jacket/"'):]
    card = card[:card.index("</a>")]
    assert card.count("<i class=") == 1 and "c-006666" in card


def test_product_gallery_by_combination(site):
    """Галерея комбинации с фото: фото в порядке из админки и технический рисунок последним.
    Для комбинации без фото — галерея с техническим рисунком."""
    product = site.by_key[("kurtki", "jacket")]
    [item] = site.gallery(product)
    assert item["variant"].key == "006666-ff9933"
    assert [p["kind"] for p in item["photos"]] == ["photo", "photo", "scheme"]
    assert item["photos"][-1]["file"] == product.image
    html = (site.out / "ru" / product.path / "index.html").read_text(encoding="utf-8")
    assert html.count('class="gallery" data-colors="006666-ff9933">') == 1
    assert html.count('class="gallery" data-scheme hidden') == 1
    assert "Основная ткань: цвет 1 из 1, Отделка: цвет 2 из 2, фото 2" in html
    assert "Основная ткань: цвет 1 из 1, Отделка: цвет 2 из 2, технический рисунок" in html


def test_product_gallery_single_color(site):
    """Одна категория цветов, фото только для белого; он и выбран при открытии страницы."""
    product = site.by_key[("staff", "coat")]
    assert [item["variant"].colors for item in site.gallery(product)] == [("#ffffff",)]
    assert site.selected_colors(product) == ["#ffffff"]
    html = (site.out / "ru" / product.path / "index.html").read_text(encoding="utf-8")
    assert html.count('class="gallery" data-colors="ffffff">') == 1
    assert html.count('class="gallery" data-scheme hidden') == 1  # технический рисунок для синего
    assert "Цвет: цвет 2 из 2, фото 1" in html


def test_products_without_photos_keep_scheme(site):
    for key in [("kurtki", "jacket-red"), ("staff", "apron")]:
        product = site.by_key[key]
        assert site.gallery(product) == []
        assert site.cover(product) == product.image
        html = (site.out / "ru" / product.path / "index.html").read_text(encoding="utf-8")
        assert 'class="gallery"' not in html


def test_product_without_colors(site):
    product = site.by_key[("staff", "apron")]
    assert site.selected_colors(product) == []
    html = (site.out / "ru" / product.path / "index.html").read_text(encoding="utf-8")
    assert 'class="color-group"' not in html


def test_card_shows_first_photo(site):
    """Карточки моделей с фото показывают первое фото, остальные — технический рисунок."""
    for key, first_photo in [(("kurtki", "jacket"), "test/jacket-photo-1.jpg"),
                             (("staff", "coat"), "test/coat-photo-1.jpg")]:
        assert site.cover(site.by_key[key]) == first_photo
        html = (site.out / "ru" / "catalog" / key[0] / "index.html").read_text(encoding="utf-8")
        assert 'class="ph full-photo"' in html and first_photo in html
    search_page = site.out / "ru" / "search"
    entries = json.loads((search_page / "index.json").read_text(encoding="utf-8"))
    assert sum(entry["photo"] for entry in entries) == 2


def test_gallery_script_uses_full_photo_class(site):
    """Переключение фото/схема в site.js включает тот же класс, что стоит в шаблоне товара."""
    script = (site.out / "static" / "js" / "site.js").read_text(encoding="utf-8")
    assert 'classList.toggle("full-photo"' in script
    assert 'toggle("photo"' not in script


def test_home_blocks_show_models_from_settings(site):
    """Панели главной — модели из content/home.json с первым фото; удалённая модель из витрины пропускается."""
    html = (site.out / "ru" / "index.html").read_text(encoding="utf-8")
    hero = html[html.index('class="hero"'):html.index('class="chips')]
    assert hero.count('<section class="ph panel full-photo">') == 2
    assert "test/jacket-photo-1.jpg" in hero and "test/coat-photo-1.jpg" in hero
    assert [p.slug for p in site.products(site.home["featured"])] == ["jacket", "coat"]


def edited_content(tmp_path, path, change):
    """Копия тестового контента, где в JSON-файле path изменено то, что делает change(data)."""
    import shutil
    content = tmp_path / "content"
    shutil.copytree(FIXTURE_CONTENT, content)
    file = content / path
    data = json.loads(file.read_text(encoding="utf-8"))
    change(data)
    file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return content


def test_deleted_home_model_is_replaced(tmp_path):
    """Модель с главной удалили в админке: сборка не падает, место занимает другая модель."""
    content = edited_content(tmp_path, "home.json", lambda home: home.update(
        hero=["jacket", "gone"], wholesale_image="gone-too"))
    site = Site(tmp_path / "out", content=content)
    site.build()
    hero = site.home_products(site.home["hero"], 2)
    assert hero[0].slug == "jacket" and hero[1].slug != "jacket"
    assert any("gone" in w for w in site.warnings) and any("gone-too" in w for w in site.warnings)


def test_deleted_category_hides_its_models(tmp_path):
    """Категорию каталога удалили в «Настройках», а модели в ней остались: они не показываются, сборка идёт."""
    def drop_first(data):
        data["categories"] = data["categories"][1:]
    original = json.loads((FIXTURE_CONTENT / "catalog" / "categories.json").read_text(encoding="utf-8"))
    dropped = original["categories"][0]["slug"]
    content = edited_content(tmp_path, "catalog/categories.json", drop_first)
    site = Site(tmp_path / "out", content=content)
    site.build()
    assert dropped not in site.by_slug
    assert any(dropped in w for w in site.warnings)


def test_deleted_color_group_is_named_by_key(tmp_path):
    """Категорию цветов удалили в «Настройках», а у модели она выбрана: сборка идёт, подпись — ключ."""
    def drop_trim(data):
        data["groups"] = [g for g in data["groups"] if g["key"] != "trim"]
    content = edited_content(tmp_path, "catalog/color-groups.json", drop_trim)
    site = Site(tmp_path / "out", content=content)
    site.build()
    jacket = site.product_by_slug["jacket"]
    assert [g.names["ru"] for g in jacket.color_groups if g.key == "trim"] == ["trim"]
    assert any("trim" in w for w in site.warnings)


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
    product = site.by_key[("kurtki", "jacket")]
    html = (site.out / lang / product.path / "index.html").read_text(encoding="utf-8")
    galleries = len(site.gallery(product))
    assert html.count(f'data-step="-1" aria-label="{ui["photo_prev"]}" hidden>') == galleries
    assert html.count(f'data-step="1" aria-label="{ui["photo_next"]}" hidden>') == galleries
    without_photos = site.by_key[("staff", "apron")]
    html = (site.out / lang / without_photos.path / "index.html").read_text(encoding="utf-8")
    assert 'class="gnav"' not in html


def test_admin_gets_color_group_names(site):
    """Поле «Комбинация цветов» в админке подписывает списки названиями категорий из этого файла."""
    published = json.loads((site.out / "admin" / "color-groups.json").read_text(encoding="utf-8"))
    source = json.loads((FIXTURE_CONTENT / "catalog" / "color-groups.json").read_text(encoding="utf-8"))
    assert published == source
