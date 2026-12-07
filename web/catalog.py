"""Загрузка каталога из content/catalog.json и приведение данных в аккуратный вид.

Исходные описания на старом сайте набраны вручную: разные тире и пробелы, опечатки,
регламенты то в отдельной строке, то внутри значения. Здесь всё это разбирается
в структуру, с которой удобно работать в шаблонах и переводить на другие языки.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

HEX_COLOR = re.compile(r"#[0-9a-f]{6}")
REGULATION = re.compile(r"т[рp]\s*тс\s*(0\d\d)\s*/\s*2011", re.IGNORECASE)

# Подпись в описании → ключ характеристики. Ключи переводятся в i18n/catalog_terms.json.
SPEC_LABELS = {
    "ткань": "fabric",
    "основная ткань": "fabric",
    "ткань верха": "outer",
    "ткань защитных накладок": "pads",
    "подкладка": "lining",
    "сьемная подстежка": "liner",
    "съемная подстежка": "liner",
    "утеплитель": "insulation",
    "прикладные материалы": "trims",
    "материал": "material",
    "материал - трикотаж": "knit",
    "материал- трикотаж": "knit",
    "защитные свойства": "protection",
}

# Опечатки в названиях изделий на старом сайте.
TITLE_FIXES = {"кур": "куртка утепленная", "кутрка утепленная": "куртка утепленная"}


@dataclass
class Spec:
    key: str
    value: str  # нормализованный текст на русском


@dataclass
class Product:
    slug: str
    category_slug: str
    number: str  # «1396» из «Модель 1396»; пусто, если у изделия собственное имя
    name_ru: str
    title_key: str  # нормализованное название изделия, ключ для перевода
    image: str  # путь относительно content/
    colors: list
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
    name_ru: str
    products: list = field(default_factory=list)

    @property
    def path(self):
        return f"catalog/{self.slug}/"

    @property
    def cover(self):
        return self.products[0].image


def normalize_value(text):
    """Единое написание составов: «хлопок - 51 %» → «хлопок 51%», «г/м2» → «г/м²»."""
    text = text.replace("полиэстер", "полиэфир").replace("лён", "лен")
    text = re.sub(r"(?<=[^\W\d])\s*-\s*(?=\d)", " ", text)  # «хлопок - 51%», но не «40х80 - 1 шт»
    text = re.sub(r"(\d)\s*%", r"\1%", text)
    text = re.sub(r"г/м\s*[2²]", "г/м²", text)
    text = re.sub(r"(\d)\s*г/м²", "\\1\u00a0г/м²", text)  # неразрывный пробел перед единицей
    text = re.sub(r",?\s*плотность\s*-?\s*(?=,|$)", "", text)  # «плотность» без числа
    text = re.sub(r"\s*(?<!\d),(?!\d)[\s,]*", ", ", text)  # запятая в «0,45» остаётся
    text = re.sub(r"(\d)\s*[хx]\s*(\d)", r"\1×\2", text)  # размеры «40х80» → «40×80»
    text = re.sub(r"\s+-\s+", " — ", text)  # оставшийся дефис с пробелами — это тире
    text = re.sub(r"[^\S\u00a0]+", " ", text)  # схлопываем пробелы, кроме неразрывного
    return text.strip(" ,.")


def normalize_title(title):
    key = re.sub(r"\s+", " ", title.strip().lower())
    key = re.sub(r"\(\s+", "(", key)
    key = re.sub(r",(?=\S)", ", ", key)
    return TITLE_FIXES.get(key, key)


def parse_description(lines):
    """Разбирает строки описания (без первой, где повторяется название)."""
    specs, regulations, logo_note = [], [], False

    def take_regulations(text):
        for number in REGULATION.findall(text):
            reg = f"ТР ТС {number}/2011"
            if reg not in regulations:
                regulations.append(reg)
        return REGULATION.sub("", text)

    for raw in lines:
        line = take_regulations(raw.strip())
        if not line.strip(" ,."):
            continue
        lower = line.lower()
        if lower.startswith("цвет") or lower.startswith("возможен"):
            continue  # цвета показываем образцами, а про выбор цвета пишем всегда
        if "логотип" in lower:
            logo_note = True
            continue
        label, sep, value = line.partition(":")
        key = SPEC_LABELS.get(label.strip().lower()) if sep else None
        if key:
            value = normalize_value(value)
            if value:
                specs.append(Spec(key, value))
        elif lower.startswith("плотность") and specs:
            specs[-1].value = normalize_value(f"{specs[-1].value}, {line}")
        else:
            specs.append(Spec("set", normalize_value(line.strip("() "))))
    return specs, regulations, logo_note


def split_protection(specs):
    """Коды защитных свойств выносим из списка характеристик в отдельное поле."""
    codes = []
    for spec in specs:
        if spec.key == "protection":
            codes += [c.strip(" .") for c in spec.value.split(",") if c.strip(" .")]
    return [s for s in specs if s.key != "protection"], codes


def unique_colors(raw):
    colors = []
    for color in raw:
        color = color.lower()
        if HEX_COLOR.fullmatch(color) and color not in colors:
            colors.append(color)
    return colors


def load(content_dir):
    data = json.loads((Path(content_dir) / "catalog.json").read_text(encoding="utf-8"))
    categories = []
    for raw_cat in data["categories"]:
        category = Category(raw_cat["slug"], raw_cat["name"].strip())
        for raw in raw_cat["products"]:
            lines = raw["description"].split("\n")
            specs, regulations, logo_note = parse_description(lines[1:])
            specs, protection = split_protection(specs)
            name = raw["name"].strip()
            number = name.removeprefix("Модель ").strip() if name.startswith("Модель ") else ""
            category.products.append(Product(
                slug=raw["slug"],
                category_slug=category.slug,
                number=number,
                name_ru=name,
                title_key=normalize_title(raw["title"] or lines[0]),
                image=raw["images"][0]["file"],
                colors=unique_colors(raw["color_swatches"]),
                specs=specs,
                regulations=regulations,
                protection=protection,
                logo_note=logo_note,
            ))
        categories.append(category)
    return categories, data["pages"]
