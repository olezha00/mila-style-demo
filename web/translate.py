"""Тексты интерфейса и переводы данных каталога для одного языка."""
import json
import re
from pathlib import Path

I18N = Path(__file__).parent / "i18n"


def load_json(name):
    return json.loads((I18N / name).read_text(encoding="utf-8"))


UI = load_json("ui.json")
# Буквы в артикулах моделей («2002-2К», «1081-Э») для английской версии.
ARTICLE_LETTERS = str.maketrans({"А": "A", "К": "K", "С": "S", "Р": "R", "Э": "E"})
TERMS = load_json("catalog_terms.json")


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
        return TERMS["categories"][category.slug][self.lang]

    def title(self, product):
        if self.lang == "ru":
            key = product.title_key
            return key[:1].upper() + key[1:]
        return TERMS["titles"][product.title_key][self.lang]

    def name(self, product):
        if product.number:
            number = product.number.translate(ARTICLE_LETTERS) if self.lang == "en" else product.number
            return TERMS["model"][self.lang].format(n=number)
        return self.title(product)

    def spec_label(self, key):
        return TERMS["spec_labels"][key][self.lang]

    def spec_value(self, value):
        if self.lang == "ru":
            return value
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
