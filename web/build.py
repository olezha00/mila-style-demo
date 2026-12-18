"""Сборка статического сайта: python web/build.py --out _site

Каталог и тексты страниц берутся из content/ (их правят в админке, web/admin/),
надписи интерфейса — из web/i18n/, шаблоны — из web/templates/.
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
from translate import TERMS, Translator

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
WEB = ROOT / "web"


def relative(from_page, target):
    """Относительная ссылка со страницы from_page («ru/catalog/») на target («static/site.css»)."""
    depth = from_page.count("/")
    return "../" * depth + target if (depth or target) else "./"


def color_class(color):
    return "c-" + color.lstrip("#")


def catalog_rules():
    """Допустимые значения полей товара: те, для которых есть подписи и переводы."""
    return {
        "spec_keys": set(TERMS["spec_labels"]) - {"regulations"},
        "protection": set(TERMS["protection"]),
    }


class Site:
    def __init__(self, out, content=CONTENT):
        """content — папка с контентом; тесты передают свою, чтобы не зависеть от правок в админке."""
        self.out = Path(out)
        self.content = Path(content)
        self.warnings = []  # что админка разрешила, а сайт обошёл; выводится в лог сборки
        self.categories = catalog.load(self.content, catalog_rules(), self.warnings)
        self.by_key = {(c.slug, p.slug): p for c in self.categories for p in c.products}
        self.by_slug = {c.slug: c for c in self.categories}
        self.product_by_slug = {p.slug: p for c in self.categories for p in c.products}
        self.home = json.loads((self.content / "home.json").read_text(encoding="utf-8"))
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

    def home_products(self, slugs, count):
        """Модели для блоков главной (content/home.json), ровно count штук.

        Модель, выбранную на главной, могут удалить из каталога: админка это разрешает.
        Тогда её место занимает первая подходящая модель каталога, а в лог идёт предупреждение.
        """
        chosen = []
        for slug in slugs:
            if slug in self.product_by_slug:
                chosen.append(self.product_by_slug[slug])
            else:
                self.warnings.append(f"content/home.json: модели «{slug}» нет в каталоге, на главной показана другая")
        spare = (p for p in self.product_by_slug.values() if p not in chosen)
        while len(chosen) < count:
            chosen.append(next(spare))
        return chosen[:count]

    def products(self, slugs):
        """Модели для витрины; удалённые из каталога пропускаем, чтобы не ломать главную."""
        return [self.product_by_slug[s] for s in slugs if s in self.product_by_slug]

    def similar(self, product):
        siblings = self.by_slug[product.category_slug].products
        start = siblings.index(product)
        others = siblings[start + 1:] + siblings[:start]
        return others[: config.SIMILAR_COUNT]

    def gallery(self, product):
        """Галереи комбинаций цветов, для которых загружены фото: [{"variant", "photos"}].

        Фото идут в том порядке, в каком их расставили в админке, технический рисунок — последним.
        """
        scheme = {"file": product.image, "kind": "scheme"}
        return [{"variant": v, "photos": [{"file": f, "kind": "photo"} for f in v.images] + [scheme]}
                for v in product.variants]

    def selected_colors(self, product):
        """Цвета, выбранные при открытии страницы: первая комбинация с фото, иначе первый цвет каждой категории."""
        if product.variants:
            return list(product.variants[0].colors)
        return [group.colors[0] for group in product.color_groups]

    def cover(self, product):
        """Картинка для карточки товара: первое фото первой комбинации, а без фото — схема."""
        if product.variants:
            return product.variants[0].images[0]
        return product.image

    def certificates(self):
        return sorted(p.name for p in (self.content / "images" / "site").glob("0[0-9][0-9].jpg"))

    def partner_logos(self):
        logos = json.loads((self.content / "partners.json").read_text(encoding="utf-8"))["logos"]
        return [catalog.media_file(logo, self.content, "content/partners.json") for logo in logos]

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
        shutil.copytree(WEB / "admin", self.out / "admin")  # админка: страница CMS и её настройки
        # Названия категорий цветов для поля «Комбинация цветов» (web/admin/color-combination.js)
        shutil.copy(self.content / "catalog" / "color-groups.json", self.out / "admin" / "color-groups.json")
        shutil.copytree(self.content / "images", self.out / "media")
        colors = sorted({c for cat in self.categories for p in cat.products for c in p.colors})
        rules = "".join(f".{color_class(c)}{{background:{c}}}\n" for c in colors)
        self.write("static/css/colors.css", "/* Создаётся при сборке из цветов каталога. */\n" + rules)

    def render_language(self, lang):
        common = {"categories": self.categories}
        [wholesale_image] = self.home_products([self.home["wholesale_image"]], 1)
        self.render(lang, "", "home.html", hero=self.home_products(self.home["hero"], 2),
                    featured=self.products(self.home["featured"]),
                    wholesale_image=wholesale_image, **common)
        self.render(lang, "catalog/", "catalog.html", **common)
        for category in self.categories:
            self.render(lang, category.path, "category.html", category=category, **common)
            for product in category.products:
                self.render(lang, product.path, "product.html", product=product, category=category,
                            similar=self.similar(product), gallery=self.gallery(product),
                            selected=self.selected_colors(product), **common)
        self.render(lang, "wholesale/", "wholesale.html", wholesale_image=wholesale_image, **common)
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
                    "photo": bool(product.variants),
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
    for warning in dict.fromkeys(site.warnings):  # без повторов: главная строится на каждом языке
        # GitHub Actions показывает такие строки на странице запуска. Перевод строки из данных
        # начал бы новую строку лога, а значит и новую команду Actions, поэтому он заменяется пробелом.
        print("::warning::" + " ".join(warning.splitlines()))
    print(f"Готово: {len(site.pages)} страниц в {site.out}")


if __name__ == "__main__":
    main()
