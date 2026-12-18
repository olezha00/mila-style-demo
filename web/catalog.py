"""Каталог из content/catalog/: категории и по файлу на модель.

Файлы правятся в админке (Sveltia CMS, см. web/admin/config.yml), поэтому всё,
что в них записано, считается непроверенным вводом. Ошибка в данных останавливает
сборку с понятным сообщением, и сломанный каталог не попадает на сайт.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SLUG = re.compile(r"[a-z0-9]+(-+[a-z0-9]+)*")
HEX_COLOR = re.compile(r"#[0-9a-f]{6}")
REGULATION = re.compile(r"ТР ТС 0\d\d/2011")
# Путь картинки, как его пишет админка: «/media/products/x.jpg».
# Только простые имена без «..», чтобы путь не вышел за папку content/images.
# SVG не принимаем: открытый напрямую, он выполняет скрипты на том же адресе, что и админка.
MEDIA_PATH = re.compile(r"/media/((?:[\w-][\w.-]*/)*[\w-][\w.-]*\.(?:jpe?g|png|gif|webp))")
LANGS = ("ru", "be", "en")


class ContentError(ValueError):
    """Ошибка в файлах контента: сообщение говорит, какой файл и какое поле поправить."""


@dataclass
class Spec:
    key: str
    value: str  # текст на русском
    translations: dict  # перевод, заданный вручную: {"be": ..., "en": ...}; пусто — переводит словарь


@dataclass
class Photo:
    color: str
    view: str  # ракурс, ключ photo_views в ui.json
    file: str  # путь относительно content/images


@dataclass
class Product:
    slug: str
    category_slug: str
    order: int
    number: str  # «1396» из «Модель 1396»; пусто, если у изделия собственное имя
    titles: dict  # {"ru": ..., "be": ..., "en": ...}
    image: str  # схема изделия, путь относительно content/images
    colors: list
    photos: list
    specs: list
    regulations: list
    protection: list
    logo_note: bool = False

    @property
    def path(self):
        return f"catalog/{self.category_slug}/{self.slug}/"


@dataclass
class Category:
    slug: str
    names: dict  # {"ru": ..., "be": ..., "en": ...}
    products: list = field(default_factory=list)

    @property
    def path(self):
        return f"catalog/{self.slug}/"


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ContentError(f"{path}: файл повреждён ({error})") from error


def text(record, key, where, required=True):
    value = record.get(key)
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ContentError(f"{where}: поле «{key}» должно быть текстом")
    value = value.strip()
    if required and not value:
        raise ContentError(f"{where}: не заполнено поле «{key}»")
    return value


def translations(record, prefix, where):
    return {lang: text(record, f"{prefix}_{lang}", where) for lang in LANGS}


def media_file(value, content_dir, where):
    """«/media/products/x.jpg» → «products/x.jpg». Файл должен лежать в content/images."""
    match = MEDIA_PATH.fullmatch(value or "")
    if not match:
        raise ContentError(f"{where}: неверный путь к картинке «{value}»")
    if not (Path(content_dir) / "images" / match[1]).is_file():
        raise ContentError(f"{where}: нет файла {value}")
    return match[1]


def choice(value, allowed, where, name):
    if value not in allowed:
        raise ContentError(f"{where}: недопустимое значение «{value}» в поле «{name}»")
    return value


def unique(values, where, name):
    if len(set(values)) != len(values):
        raise ContentError(f"{where}: в поле «{name}» есть повторы")
    return values


def load_categories(content_dir):
    where = "content/catalog/categories.json"
    categories = []
    for raw in read_json(Path(content_dir) / "catalog" / "categories.json")["categories"]:
        slug = text(raw, "slug", where)
        if not SLUG.fullmatch(slug):
            raise ContentError(f"{where}: адрес категории «{slug}» — только латиница, цифры и дефис")
        categories.append(Category(slug, translations(raw, "name", f"{where}, «{slug}»")))
    unique([c.slug for c in categories], where, "slug")
    return categories


def load_product(path, content_dir, rules):
    raw = read_json(path)
    where = f"content/catalog/products/{path.name}"
    slug = text(raw, "slug", where)
    if not SLUG.fullmatch(slug):
        raise ContentError(f"{where}: адрес модели «{slug}» — только латиница, цифры и дефис")
    order = raw.get("order", 0)
    if not isinstance(order, int) or isinstance(order, bool):
        raise ContentError(f"{where}: порядок должен быть целым числом")

    colors = [c.lower() for c in raw.get("colors") or []]
    for color in colors:
        if not HEX_COLOR.fullmatch(color):
            raise ContentError(f"{where}: цвет «{color}» должен быть в виде #rrggbb")
    unique(colors, where, "colors")

    photos = []
    for photo in raw.get("photos") or []:
        color = text(photo, "color", where).lower()
        photos.append(Photo(
            color=choice(color, colors, where, "фото: цвет (сначала добавьте цвет в список цветов)"),
            view=choice(text(photo, "view", where), rules["views"], where, "фото: ракурс"),
            file=media_file(photo.get("image"), content_dir, where),
        ))

    specs = []
    for spec in raw.get("specs") or []:
        manual = {lang: text(spec, f"value_{lang}", where, required=False) for lang in ("be", "en")}
        specs.append(Spec(
            key=choice(text(spec, "key", where), rules["spec_keys"], where, "характеристика"),
            value=text(spec, "value", where),
            translations={lang: value for lang, value in manual.items() if value},
        ))

    regulations = unique(raw.get("regulations") or [], where, "regulations")
    for reg in regulations:
        if not isinstance(reg, str) or not REGULATION.fullmatch(reg):
            raise ContentError(f"{where}: регламент «{reg}» должен быть в виде «ТР ТС 019/2011»")
    protection = unique(raw.get("protection") or [], where, "protection")
    for code in protection:
        choice(code, rules["protection"], where, "защитные свойства")

    return Product(
        slug=slug,
        category_slug=text(raw, "category", where),
        order=order,
        number=text(raw, "number", where, required=False),
        titles=translations(raw, "title", where),
        image=media_file(raw.get("scheme"), content_dir, where),
        colors=colors,
        photos=photos,
        specs=specs,
        regulations=regulations,
        protection=protection,
        logo_note=raw.get("logo_note") is True,
    )


def load(content_dir, rules):
    """Категории с товарами по порядку. rules — допустимые значения полей:
    {"views": ракурсы фото, "spec_keys": ключи характеристик, "protection": коды защиты}."""
    categories = load_categories(content_dir)
    by_slug = {c.slug: c for c in categories}
    products = [load_product(p, content_dir, rules)
                for p in sorted((Path(content_dir) / "catalog" / "products").glob("*.json"))]
    unique([p.slug for p in products], "content/catalog/products", "slug")
    for product in sorted(products, key=lambda p: (p.order, p.slug)):
        category = by_slug.get(product.category_slug)
        if category is None:
            raise ContentError(f"Модель {product.slug}: нет категории «{product.category_slug}»")
        category.products.append(product)
    return [c for c in categories if c.products]  # пустую категорию не показываем, пока в ней нет моделей
