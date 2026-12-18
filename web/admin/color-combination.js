/*
 * Поле «Комбинация цветов» в «Фото по комбинациям цветов».
 *
 * Показывает по выпадающему списку на каждую категорию из поля «Цвета» той же модели,
 * в том же порядке, поэтому редактору не нужно следить за количеством и порядком цветов.
 * Значение сохраняется так же, как раньше: список «#rrggbb» по порядку категорий.
 *
 * Названия категорий («Основная ткань») берутся из /admin/color-groups.json, который
 * сборка копирует из content/catalog/color-groups.json. Новая категория до пересборки
 * сайта показывается по ключу (например, trim).
 *
 * Компонент написан на window.h (React.createElement), которую предоставляет Sveltia CMS.
 */
"use strict";

(function registerColorCombination() {
  if (typeof window === "undefined" || !window.CMS) return;
  const h = window.h;

  /** Ключ категории → русское название; загружается один раз при открытии админки. */
  const groupNames = {};
  const namesLoaded = fetch("color-groups.json")
    .then((response) => (response.ok ? response.json() : { groups: [] }))
    .then((data) => {
      for (const group of data.groups || []) groupNames[group.key] = group.name_ru;
    })
    .catch((error) => {
      // Без названий поле всё равно работает, просто подписи — ключи категорий.
      console.warn("Не удалось загрузить названия категорий цветов", error);
    });

  /** Immutable.js-значения CMS → обычные массивы и объекты. */
  function plain(value) {
    return value && typeof value.toJS === "function" ? value.toJS() : value;
  }

  /** Категории цветов модели из поля «Цвета»: [{group, values}]. */
  function productGroups(entry) {
    const groups = plain(entry && entry.getIn(["data", "colors"])) || [];
    return groups.map((group) => ({
      key: group.group || "",
      values: (group.values || []).map((color) => String(color).toLowerCase()),
    }));
  }

  /**
   * Комбинация по числу категорий: лишние цвета (категорию удалили) отбрасываются,
   * для новой категории подставляется её первый цвет. Так новая комбинация сразу корректна.
   */
  function fitToGroups(colors, groups) {
    return groups.map((group, i) => colors[i] || group.values[0] || "");
  }

  function sameColors(a, b) {
    return a.length === b.length && a.every((color, i) => color === b[i]);
  }

  function swatch(color) {
    return h("span", {
      "aria-hidden": "true",
      style: {
        display: "inline-block", width: "1.4em", height: "1.4em", borderRadius: "50%",
        border: "1px solid #999", background: color || "transparent", flex: "none",
      },
    });
  }

  function colorSelect({ group, color, id, onPick }) {
    // Цвет, которого больше нет в категории, остаётся в списке с пометкой,
    // чтобы редактор увидел его, а проверка перед сохранением (checks.js) не дала сохранить.
    const missing = color && !group.values.includes(color);
    const options = [
      ...(color ? [] : [h("option", { key: "", value: "" }, "— выберите цвет —")]),
      ...(missing ? [h("option", { key: color, value: color }, `${color} (нет в категории)`)] : []),
      ...group.values.map((value) => h("option", { key: value, value }, value)),
    ];
    return h("label", {
      key: group.key,
      style: { display: "flex", alignItems: "center", gap: "0.6em", margin: "0.3em 0" },
    },
    h("span", { style: { minWidth: "9em" } }, groupNames[group.key] || group.key || "Категория"),
    swatch(color),
    h("select", { id, value: color, onChange: (event) => onPick(event.target.value) }, options));
  }

  /** Текущее значение поля: «#rrggbb» в нижнем регистре. */
  function currentColors(props) {
    return (plain(props.value) || []).map((color) => String(color).toLowerCase());
  }

  const Control = window.createClass({
    componentDidMount() {
      this.fitValue();
      namesLoaded.then(() => this.mounted && this.forceUpdate()); // подписи появились позже поля
      this.mounted = true;
    },

    componentDidUpdate() {
      this.fitValue(); // в «Цвета» добавили или удалили категорию
    },

    componentWillUnmount() {
      this.mounted = false;
    },

    /** Подгоняет число цветов под число категорий, чтобы значение и предпросмотр совпадали с полем. */
    fitValue() {
      const groups = productGroups(this.props.entry);
      const value = currentColors(this.props);
      const fitted = fitToGroups(value, groups);
      if (!sameColors(value, fitted)) this.props.onChange(fitted);
    },

    render() {
      const groups = productGroups(this.props.entry);
      if (!groups.length) {
        return h("p", null, "Сначала добавьте категории цветов в поле «Цвета» выше.");
      }
      const value = currentColors(this.props);
      const pick = (index, color) => {
        const next = fitToGroups(value, groups);
        next[index] = color;
        this.props.onChange(next);
      };
      return h("div", { className: this.props.classNameWrapper },
        groups.map((group, index) => colorSelect({
          group,
          color: value[index] || "",
          id: index === 0 ? this.props.forID : undefined,
          onPick: (color) => pick(index, color),
        })));
    },
  });

  /** Предпросмотр справа: кружки цветов с кодами. */
  function Preview(props) {
    const colors = plain(props.value) || [];
    return h("p", { style: { display: "flex", gap: "1em", flexWrap: "wrap" } },
      colors.map((color, index) => h("span", {
        key: index, style: { display: "inline-flex", alignItems: "center", gap: "0.4em" },
      }, swatch(color), color)));
  }

  window.CMS.registerFieldType({
    name: "color_combination", controlComponent: Control, previewComponent: Preview,
  });
})();
