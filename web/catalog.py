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
MAX_IMAGES = 10  # фото на одну комбинацию цветов


class ContentError(ValueError):
    """Ошибка в файлах контента: сообщение говорит, какой файл и какое поле поправить."""


@dataclass
class Spec:
    key: str
    value: str  # текст на русском
    translations: dict  # перевод, заданный вручную: {"be": ..., "en": ...}; пусто — переводит словарь


@dataclass
class ColorGroup:
    """Категория цветов модели, например «Основная ткань» или «Отделка»."""
    key: str
    names: dict  # {"ru": ..., "be": ..., "en": ...}
    colors: list  # «#rrggbb» по порядку


@dataclass
class Variant:
    """Комбинация цветов (по одному из каждой категории модели) и её фото."""
    colors: tuple
    images: list  # пути относительно content/images

    @property
    def key(self):
        """«006666-ff9933»: по этому ключу site.js находит галерею выбранной комбинации."""
        return "-".join(c.lstrip("#") for c in self.colors)


@dataclass
class Product:
    slug: str
    category_slug: str
    order: int
    number: str  # «1396» из «Модель 1396»; пусто, если у изделия собственное имя
    titles: dict  # {"ru": ..., "be": ..., "en": ...}
    image: str  # схема изделия, путь относительно content/images
    color_groups: list
    variants: list
    specs: list
    regulations: list
    protection: list
    logo_note: bool = False

    @property
    def path(self):
        return f"catalog/{self.category_slug}/{self.slug}/"

    @property
    def colors(self):
        return [color for group in self.color_groups for color in group.colors]

    @property
    def combinations_count(self):
        count = 1
        for group in self.color_groups:
            count *= len(group.colors)
        return count if self.color_groups else 0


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


def load_color_groups(content_dir):
    """Словарь категорий цветов: {ключ: названия на трёх языках}."""
    where = "content/catalog/color-groups.json"
    groups = {}
    for raw in read_json(Path(content_dir) / "catalog" / "color-groups.json")["groups"]:
        key = text(raw, "key", where)
        if not SLUG.fullmatch(key):
            raise ContentError(f"{where}: ключ «{key}» — только латиница, цифры и дефис")
        if key in groups:
            raise ContentError(f"{where}: ключ «{key}» повторяется")
        groups[key] = translations(raw, "name", f"{where}, «{key}»")
    return groups


def hex_color(value, where):
    color = value.lower() if isinstance(value, str) else ""
    if not HEX_COLOR.fullmatch(color):
        raise ContentError(f"{where}: цвет «{value}» должен быть в виде #rrggbb")
    return color


def load_colors(raw, group_names, where, warnings):
    """Категории цветов модели: в каждой хотя бы один цвет, без повторов."""
    groups = []
    for item in raw.get("colors") or []:
        key = text(item, "group", where)
        if not SLUG.fullmatch(key):
            raise ContentError(f"{where}: ключ категории цветов «{key}» — только латиница, цифры и дефис")
        names = group_names.get(key)
        if names is None:
            # Категорию удалили в «Настройках», а у модели она осталась: админка это разрешает,
            # поэтому сборка не падает, а подписывает категорию её ключом.
            warnings.append(f"{where}: категории цветов «{key}» нет в настройках, на сайте она подписана ключом")
            names = {lang: key for lang in LANGS}
        colors = unique([hex_color(c, where) for c in item.get("values") or []], where, "цвета")
        if not colors:
            raise ContentError(f"{where}: в категории цветов «{key}» нет ни одного цвета")
        groups.append(ColorGroup(key, names, colors))
    unique([g.key for g in groups], where, "категории цветов")
    return groups


def load_variants(raw, groups, content_dir, where):
    """Фото по комбинациям: в комбинации по одному цвету из каждой категории, в том же порядке."""
    variants = []
    for item in raw.get("variants") or []:
        colors = tuple(hex_color(c, where) for c in item.get("colors") or [])
        if len(colors) != len(groups) or any(c not in g.colors for c, g in zip(colors, groups)):
            raise ContentError(f"{where}: комбинация {', '.join(colors) or '(пусто)'} должна содержать "
                               "по одному цвету из каждой категории, в том же порядке, что и категории")
        images = [media_file(image, content_dir, where) for image in item.get("images") or []]
        if not 1 <= len(images) <= MAX_IMAGES:
            raise ContentError(f"{where}: у комбинации {', '.join(colors)} должно быть от 1 до {MAX_IMAGES} фото")
        variants.append(Variant(colors, images))
    unique([v.colors for v in variants], where, "комбинации цветов")
    return variants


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


def load_product(path, content_dir, rules, group_names, warnings):
    raw = read_json(path)
    where = f"content/catalog/products/{path.name}"
    slug = text(raw, "slug", where)
    if not SLUG.fullmatch(slug):
        raise ContentError(f"{where}: адрес модели «{slug}» — только латиница, цифры и дефис")
    order = raw.get("order", 0)
    if not isinstance(order, int) or isinstance(order, bool):
        raise ContentError(f"{where}: порядок должен быть целым числом")

    color_groups = load_colors(raw, group_names, where, warnings)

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

    category_slug = text(raw, "category", where)
    if not SLUG.fullmatch(category_slug):
        raise ContentError(f"{where}: адрес категории «{category_slug}» — только латиница, цифры и дефис")

    return Product(
        slug=slug,
        category_slug=category_slug,
        order=order,
        number=text(raw, "number", where, required=False),
        titles=translations(raw, "title", where),
        image=media_file(raw.get("scheme"), content_dir, where),
        color_groups=color_groups,
        variants=load_variants(raw, color_groups, content_dir, where),
        specs=specs,
        regulations=regulations,
        protection=protection,
        logo_note=raw.get("logo_note") is True,
    )


def load(content_dir, rules, warnings=None):
    """Категории с товарами по порядку. rules — допустимые значения полей:
    {"spec_keys": ключи характеристик, "protection": коды защиты}.

    warnings — список, куда пишутся проблемы, которые админка допускает (удалили категорию,
    на которую ссылаются модели): сборка их обходит, а не останавливается.
    """
    warnings = [] if warnings is None else warnings
    categories = load_categories(content_dir)
    group_names = load_color_groups(content_dir)
    by_slug = {c.slug: c for c in categories}
    products = [load_product(p, content_dir, rules, group_names, warnings)
                for p in sorted((Path(content_dir) / "catalog" / "products").glob("*.json"))]
    unique([p.slug for p in products], "content/catalog/products", "slug")
    for product in sorted(products, key=lambda p: (p.order, p.slug)):
        category = by_slug.get(product.category_slug)
        if category is None:
            warnings.append(f"Модель {product.slug}: категории «{product.category_slug}» нет в настройках, "
                            "модель не показана на сайте. Выберите ей категорию в админке.")
            continue
        category.products.append(product)
    return [c for c in categories if c.products]  # пустую категорию не показываем, пока в ней нет моделей
