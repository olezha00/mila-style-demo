"""Сборка статического сайта: python web/build.py --out _site

Каталог и тексты берутся из content/ и web/i18n/, шаблоны — из web/templates/.
Все ссылки относительные, поэтому сайт работает и в подпапке GitHub Pages, и локально.
"""
import argparse
import datetime
import hashlib
import json
import shutil
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

import catalog
import config
from translate import Translator

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
WEB = ROOT / "web"


def relative(from_page, target):
    """Относительная ссылка со страницы from_page («ru/catalog/») на target («static/site.css»)."""
    depth = from_page.count("/")
    return "../" * depth + target if (depth or target) else "./"


def color_class(color):
    return "c-" + color.lstrip("#")


class Site:
    def __init__(self, out):
        self.out = Path(out)
        self.categories, self.content_pages = catalog.load(CONTENT)
        self.by_key = {(c.slug, p.slug): p for c in self.categories for p in c.products}
        self.by_slug = {c.slug: c for c in self.categories}
        self.env = Environment(
            loader=FileSystemLoader(WEB / "templates"),
            autoescape=select_autoescape(["html", "xml"]),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.env.globals.update(config=config, year=datetime.date.today().year, color_class=color_class,
                                cover=self.cover)
        self.pages = []  # пути всех страниц для sitemap

    # --- данные для шаблонов -------------------------------------------------

    def products(self, keys):
        return [self.by_key[k] for k in keys]

    def similar(self, product):
        siblings = self.by_slug[product.category_slug].products
        start = siblings.index(product)
        others = siblings[start + 1:] + siblings[:start]
        return others[: config.SIMILAR_COUNT]

    def gallery(self, product):
        """Фото товара по цветам: {цвет: [фото..., схема]}.

        Фото лежат в content/images/photos/<категория>/<модель>/<цвет без #>/ и идут
        по имени файла: «1-front.jpg», «2-back.jpg»… Часть после номера — ракурс
        (ключ photo_views в ui.json). Схема товара всегда последняя.
        """
        folder = Path("photos") / product.category_slug / product.slug
        scheme = {"file": product.image.removeprefix("images/"), "view": "scheme", "mask": None}
        result = {}
        for color in product.colors:
            files = sorted((CONTENT / "images" / folder / color.lstrip("#")).glob("*.jpg"))
            if files:
                photos = [self.photo(folder / color.lstrip("#") / f.name) for f in files]
                result[color] = photos + [scheme]
                if self.recolor(product):
                    break  # остальные цвета браузер перекрасит из фото этого цвета
        return result

    def photo(self, path):
        """Фото для галереи: файл, ракурс и маска ткани, если она есть."""
        mask = path.with_suffix(".mask.png")
        return {"file": path.as_posix(), "view": path.stem.split("-", 1)[1],
                "mask": mask.as_posix() if (CONTENT / "images" / mask).exists() else None}

    def recolor(self, product):
        """Перекрашивать ли фото этой модели в браузере (config.RECOLOR)."""
        return (product.category_slug, product.slug) in config.RECOLOR

    def cover(self, product):
        """Картинка для карточки товара: первое фото галереи, а без фото — схема."""
        gallery = self.gallery(product)
        if gallery:
            first_color = next(iter(gallery.values()))
            return first_color[0]["file"]
        return product.image.removeprefix("images/")

    def certificates(self):
        return sorted(p.name for p in (CONTENT / "images" / "site").glob("0[0-9][0-9].jpg"))

    def partner_logos(self):
        images = self.content_pages["partners"]["images"]
        return [Path(img["file"]).name for img in images if "logo.png" not in img["file"]]

    # --- вывод ---------------------------------------------------------------

    def render(self, lang, page, template, **context):
        """page — путь страницы внутри языка: «», «catalog/», «catalog/fartuki/»."""
        path = f"{lang}/{page}"
        alternates = {other: f"{other}/{page}" for other in config.LANGS}
        html = self.env.get_template(template).render(
            lang=lang,
            t=Translator(lang),
            page=page,
            url=lambda target: relative(path, target),
            lang_url=lambda target: relative(path, f"{lang}/{target}"),
            alternates=alternates,
            **context,
        )
        self.write(path + "index.html", html)
        self.pages.append(path)

    def version(self, path):
        """Короткий хеш содержимого файла: меняется вместе с файлом и сбрасывает кеш браузера."""
        return hashlib.sha256((self.out / path).read_bytes()).hexdigest()[:10]

    def write(self, rel_path, text):
        target = self.out / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def build(self):
        if self.out.exists():
            shutil.rmtree(self.out)
        self.copy_assets()
        # Ссылки на стили и скрипт получают ?v=<хеш>, чтобы после обновления сайта
        # браузер не показывал старую версию из кеша (GitHub Pages кеширует файлы на 10 минут).
        self.env.globals["versioned"] = lambda path: f"{path}?v={self.version(path)}"
        for lang in config.LANGS:
            self.render_language(lang)
        self.render_root_files()

    def copy_assets(self):
        shutil.copytree(WEB / "static", self.out / "static")
        shutil.copytree(CONTENT / "images", self.out / "media")
        colors = sorted({c for cat in self.categories for p in cat.products for c in p.colors})
        rules = "".join(f".{color_class(c)}{{background:{c}}}\n" for c in colors)
        self.write("static/css/colors.css", "/* Создаётся при сборке из цветов каталога. */\n" + rules)

    def render_language(self, lang):
        common = {"categories": self.categories}
        self.render(lang, "", "home.html", hero=self.products(config.HERO),
                    featured=self.products(config.FEATURED),
                    wholesale_image=self.by_key[config.WHOLESALE_IMAGE], **common)
        self.render(lang, "catalog/", "catalog.html", **common)
        for category in self.categories:
            self.render(lang, category.path, "category.html", category=category, **common)
            for product in category.products:
                self.render(lang, product.path, "product.html", product=product, category=category,
                            similar=self.similar(product), gallery=self.gallery(product),
                            recolor=self.recolor(product), **common)
        self.render(lang, "wholesale/", "wholesale.html",
                    wholesale_image=self.by_key[config.WHOLESALE_IMAGE], **common)
        self.render(lang, "about/", "about.html", **common)
        self.render(lang, "quality/", "quality.html", certificates=self.certificates(), **common)
        self.render(lang, "partners/", "partners.html", logos=self.partner_logos(), **common)
        self.render(lang, "contacts/", "contacts.html", **common)
        self.write_search_index(lang)  # до страницы поиска: ей нужен хеш индекса для ?v=
        self.render(lang, "search/", "search.html", **common)

    def write_search_index(self, lang):
        """Индекс для поиска в браузере: по записи на товар, ссылки относительно страницы поиска."""
        t = Translator(lang)
        search_page = f"{lang}/search/"
        entries = []
        for category in self.categories:
            for product in category.products:
                cover = self.cover(product)
                entries.append({
                    "name": t.name(product),
                    "title": t.title(product),
                    "category": t.category(category),
                    "url": relative(search_page, f"{lang}/{product.path}"),
                    "image": relative(search_page, "media/" + cover),
                    "photo": cover.startswith("photos/"),
                })
        self.write(search_page + "index.json", json.dumps(entries, ensure_ascii=False, separators=(",", ":")))

    def render_root_files(self):
        root = self.env.get_template("root.html").render(t=Translator(config.DEFAULT_LANG), url=lambda t: t)
        self.write("index.html", root)
        not_found = self.env.get_template("404.html").render(
            t=Translator(config.DEFAULT_LANG), base=config.BASE_PATH)
        self.write("404.html", not_found)
        self.write(".nojekyll", "")
        if config.INDEXABLE:
            self.write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {config.SITE_URL}/sitemap.xml\n")
            urls = "".join(f"<url><loc>{xml_escape(config.SITE_URL + '/' + p)}</loc></url>" for p in self.pages)
            self.write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>'
                       f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')
        else:
            self.write("robots.txt", "User-agent: *\nDisallow: /\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "_site"), help="папка для готового сайта")
    args = parser.parse_args()
    site = Site(args.out)
    site.build()
    print(f"Готово: {len(site.pages)} страниц в {site.out}")


if __name__ == "__main__":
    main()
