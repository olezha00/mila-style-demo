/*
 * Проверки записи перед сохранением в админке.
 *
 * Простые правила (обязательные поля, формат адреса, до 10 фото) заданы в config.yml.
 * Здесь — правила, которые связывают несколько полей одной записи и которые иначе
 * всплыли бы только при сборке сайта (web/catalog.py): комбинации цветов, повторы.
 * Если что-то не так, CMS не сохраняет запись и показывает окно с текстом ошибки.
 *
 * problems() — обычная функция без доступа к странице, её проверяют тесты
 * (tests/test_admin_checks.py) на всех файлах контента.
 */
"use strict";

const PRODUCTS_FOLDER = "content/catalog/products/";

/** Повторяющиеся значения списка, без учёта регистра. */
function duplicates(values) {
  const seen = new Set();
  const repeated = new Set();
  for (const value of values) {
    const key = String(value).toLowerCase();
    if (seen.has(key)) repeated.add(value);
    seen.add(key);
  }
  return [...repeated];
}

/** Ошибки о повторах: «"Поле": "значение" указано дважды.» */
function repeatProblems(values, fieldLabel) {
  return duplicates(values).map((value) => `«${fieldLabel}»: «${value}» указано дважды.`);
}

function lower(colors) {
  return (colors || []).map((color) => String(color).toLowerCase());
}

/** Модель: категории цветов и фото по комбинациям согласованы между собой. */
function productProblems(data) {
  const groups = data.colors || [];
  const found = repeatProblems(groups.map((group) => group.group), "Цвета → Категория цветов");
  for (const group of groups) {
    found.push(...repeatProblems(lower(group.values), `Цвета → ${group.group}`));
  }

  const combinations = (data.variants || []).map((variant) => lower(variant.colors));
  for (const colors of combinations) {
    const fits = colors.length === groups.length &&
      colors.every((color, i) => lower(groups[i].values).includes(color));
    if (!fits) {
      found.push(
        `Фото по комбинациям цветов: комбинация «${colors.join(", ") || "пусто"}» должна содержать ` +
        `${groups.length} цв. — по одному из каждой категории в «Цвета», в том же порядке ` +
        "и только из перечисленных там цветов.",
      );
    }
  }
  found.push(...repeatProblems(combinations.map((colors) => colors.join(", ")),
    "Фото по комбинациям цветов"));
  found.push(...repeatProblems(data.regulations || [], "Технические регламенты"));
  return found;
}

/** Ошибки записи; path — путь файла в репозитории, data — его содержимое. */
function problems(path, data) {
  if (path.startsWith(PRODUCTS_FOLDER)) return productProblems(data);
  if (path === "content/catalog/categories.json") {
    return repeatProblems((data.categories || []).map((c) => c.slug), "Категории → Адрес страницы");
  }
  if (path === "content/catalog/color-groups.json") {
    return repeatProblems((data.groups || []).map((g) => g.key), "Категории цветов → Ключ");
  }
  return [];
}

if (typeof window !== "undefined" && window.CMS) {
  window.CMS.registerEventListener({
    name: "preSave",
    handler: ({ entry }) => {
      const found = problems(entry.get("path") || "", entry.get("data").toJS());
      if (found.length) {
        // Окно ошибки показывает текст одной строкой, поэтому пункты нумеруются.
        const list = found.map((problem, i) => `${i + 1}) ${problem}`).join(" ");
        throw new Error(`Запись не сохранена. Исправьте: ${list}`);
      }
    },
  });
}

if (typeof module !== "undefined") module.exports = { problems };
