# Контент текущего сайта mila-style.by

Выгрузка от 2026-12-07, собрана скриптом `tools/scrape.py`. Данные взяты с сайта как есть, ничего не дописано.

## Что внутри

- `catalog.json` — каталог и тексты страниц.
- `images/products/` — по одному изображению на модель, имя `<категория>__<модель>.<ext>`.
- `images/categories/` — изображение каждой из 15 категорий.
- `images/site/` — логотип, баннер главной, 24 скана сертификатов со страницы «Качество» (уменьшены до 1600 px по длинной стороне), логотипы партнёров.

## Структура `catalog.json`

```
source, scraped_at
categories[]: slug, name, url, image, products[]
  products[]: slug, url, name, title, description, color_swatches[], price, images[]
pages: home | about | quality | contacts | partners
  each: url, title, text, images[]
```

- `description` — текст карточки товара построчно (ткань, плотность, ТР ТС, подкладка, защитные свойства).
- `color_swatches` — цвета ткани, указанные на сайте образцами (hex).
- `price` — всегда `null`: цен на сайте нет.
- `pages.*.text` содержит и пункты меню, и подвал старого сайта: при вёрстке берём только нужные абзацы.

## Цифры

15 категорий, 176 моделей, у каждой есть изображение и описание. 172 изображения — технические эскизы (около 314×400 px) с водяным знаком «Мила-Стиль», 4 — фотографии.

## Как обновить

```
pip install -r tools/requirements.txt
python tools/scrape.py content/
```
