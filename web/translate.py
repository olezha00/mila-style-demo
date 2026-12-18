"""Тексты интерфейса и переводы данных каталога для одного языка."""
import json
import re
from pathlib import Path

I18N = Path(__file__).parent / "i18n"
# Тексты страниц, которые правятся в админке. Остальные надписи интерфейса — в i18n/ui.json.
TEXTS_FILE = Path(__file__).parent.parent / "content" / "texts.json"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# Тексты из админки могут быть строкой или списком строк (абзацы, шаги).
LIST_TEXTS = {"ws_steps", "about_text", "quality_text"}


def check_texts(texts, ui):
    """Тексты из админки: те же ключи на каждом языке, без пересечения с надписями интерфейса."""
    keys = set(texts["ru"])
    for lang in ui:
        if set(texts.get(lang, {})) != keys:
            raise ValueError(f"{TEXTS_FILE}: на языке «{lang}» другой набор текстов, чем на русском")
        if keys & set(ui[lang]):
            raise ValueError(f"{TEXTS_FILE}: ключи {sorted(keys & set(ui[lang]))} уже есть в ui.json")
        for key, value in texts[lang].items():
            is_list = isinstance(value, list) and all(isinstance(item, str) for item in value)
            if not (is_list if key in LIST_TEXTS else isinstance(value, str)):
                raise ValueError(f"{TEXTS_FILE}: неверный тип значения «{key}» ({lang})")


def load_ui():
    """Надписи интерфейса вместе с текстами страниц: {язык: {ключ: текст}}."""
    ui, texts = load_json(I18N / "ui.json"), load_json(TEXTS_FILE)
    check_texts(texts, ui)
    return {lang: {**labels, **texts[lang]} for lang, labels in ui.items()}


UI = load_ui()
# Буквы в артикулах моделей («2002-2К», «1081-Э») для английской версии.
ARTICLE_LETTERS = str.maketrans({"А": "A", "К": "K", "С": "S", "Р": "R", "Э": "E"})
TERMS = load_json(I18N / "catalog_terms.json")


def plural_index(lang, n):
    """Индекс формы слова: 0 — «модель», 1 — «модели», 2 — «моделей» (для en: 0 или 1)."""
    if lang == "en":
        return 0 if n == 1 else 1
    if n % 10 == 1 and n % 100 != 11:
        return 0
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return 1
    return 2


class Translator:
    def __init__(self, lang):
        self.lang = lang
        self.ui = UI[lang]
        # Длинные термины заменяем первыми, чтобы «лента светоотражающая» не разобралась по словам.
        terms = sorted(TERMS["terms"].items(), key=lambda kv: -len(kv[0]))
        self._terms = [(re.compile(rf"(?<!\w){re.escape(ru)}(?!\w)"), tr.get(lang, ru)) for ru, tr in terms]

    def models(self, n):
        return f"{n} {self.ui['models_forms'][plural_index(self.lang, n)]}"

    def category(self, category):
        return category.names[self.lang]

    def title(self, product):
        return product.titles[self.lang]

    def name(self, product):
        if product.number:
            number = product.number.translate(ARTICLE_LETTERS) if self.lang == "en" else product.number
            return TERMS["model"][self.lang].format(n=number)
        return self.title(product)

    def combination(self, product, colors):
        """Подпись комбинации для фото: «Основная ткань: цвет 1 из 1, Отделка: цвет 2 из 3»."""
        parts = []
        for group, color in zip(product.color_groups, colors):
            option = self.ui["color_option"].format(n=group.colors.index(color) + 1, total=len(group.colors))
            parts.append(f"{group.names[self.lang]}: {option.lower()}")
        return ", ".join(parts)

    def color_choice(self, product, colors):
        """Выбранные цвета для заявки: «Основная ткань: #006666; Отделка: #ff9933». Так же пишет site.js."""
        return "; ".join(f"{group.names[self.lang]}: {color}" for group, color in zip(product.color_groups, colors))

    def spec_label(self, key):
        return TERMS["spec_labels"][key][self.lang]

    def spec_value(self, spec):
        """Значение характеристики: перевод, заданный в админке, а без него — замена терминов по словарю."""
        if self.lang == "ru":
            return spec.value
        if self.lang in spec.translations:
            return spec.translations[self.lang]
        value = spec.value
        for pattern, replacement in self._terms:
            value = pattern.sub(replacement, value)
        if self.lang == "en":
            value = re.sub(r"(\d),(\d)", r"\1.\2", value)  # «0,45 cm» → «0.45 cm»
        return value

    def protection(self, code):
        """Расшифровка кода защиты. Неизвестный код роняет сборку (KeyError), null — расшифровки нет."""
        return TERMS["protection"][code][self.lang] or ""

    def regulation(self, reg):
        return reg.replace("ТР ТС", "TR CU") if self.lang == "en" else reg
