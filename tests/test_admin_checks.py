"""Проверки админки перед сохранением (web/admin/checks.js).

Скрипт запускается в Node: текущий контент должен проходить проверки, а ошибки,
которые раньше всплывали только при сборке, должны ловиться ещё в админке.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ROOT / "web" / "admin" / "checks.js"
CONTENT = ROOT / "content"
PRODUCT = "content/catalog/products/model-1.json"

# Читает из stdin список [путь, данные] и печатает списки ошибок для каждой записи.
RUNNER = """
const { problems } = require(process.argv[1]);
const records = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(records.map(([path, data]) => problems(path, data))));
"""

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="нужен Node.js")


def problems(*records):
    """Ошибки checks.js для записей (путь, данные), по списку на запись."""
    result = subprocess.run(
        ["node", "-e", RUNNER, str(CHECKS)],
        input=json.dumps(records), capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


def product(colors, variants, regulations=()):
    return {
        "colors": [{"group": group, "values": values} for group, values in colors],
        "variants": [{"colors": combination, "images": ["/media/x.jpg"]} for combination in variants],
        "regulations": list(regulations),
    }


def test_current_content_passes():
    files = [CONTENT / "catalog" / "categories.json", CONTENT / "catalog" / "color-groups.json",
             *sorted((CONTENT / "catalog" / "products").glob("*.json"))]
    records = [(path.relative_to(ROOT).as_posix(), json.loads(path.read_text(encoding="utf-8")))
               for path in files]
    assert problems(*records) == [[] for _ in records]


def test_valid_product_passes():
    record = product([("main", ["#006666"]), ("trim", ["#ffff00", "#FF9933"])],
                     [["#006666", "#ff9933"], ["#006666", "#FFFF00"]])
    assert problems((PRODUCT, record)) == [[]]


@pytest.mark.parametrize("variants", [
    [["#006666"]],  # нет цвета отделки
    [["#ff9933", "#006666"]],  # не тот порядок
    [["#006666", "#123456"]],  # цвета нет в списке
    [["#006666", "#ff9933", "#ff9933"]],  # лишний цвет
])
def test_wrong_combination_is_caught(variants):
    record = product([("main", ["#006666"]), ("trim", ["#ff9933"])], variants)
    [found] = problems((PRODUCT, record))
    assert len(found) == 1 and "комбинация" in found[0]


def test_combination_without_color_groups_is_caught():
    [found] = problems((PRODUCT, product([], [["#006666"]])))
    assert "должна содержать 0 цв." in found[0]


@pytest.mark.parametrize("record, field", [
    (product([("main", ["#006666"]), ("main", ["#ff0000"])], []), "Категория цветов"),
    (product([("main", ["#006666", "#006666"])], []), "Цвета → main"),
    (product([("main", ["#006666"])], [["#006666"], ["#006666"]]), "Фото по комбинациям"),
    (product([], [], ["ТР ТС 019/2011", "ТР ТС 019/2011"]), "регламенты"),
])
def test_repeats_in_product_are_caught(record, field):
    [found] = problems((PRODUCT, record))
    assert len(found) == 1 and field in found[0] and "дважды" in found[0]


def test_repeats_in_settings_are_caught():
    categories = {"categories": [{"slug": "coats"}, {"slug": "coats"}]}
    groups = {"groups": [{"key": "trim"}, {"key": "trim"}]}
    found = problems(("content/catalog/categories.json", categories),
                     ("content/catalog/color-groups.json", groups))
    assert [len(f) for f in found] == [1, 1]


def test_other_files_are_not_checked():
    assert problems(("content/texts.json", {"anything": 1})) == [[]]
