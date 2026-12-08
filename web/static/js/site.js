// Небольшие улучшения поверх статического HTML. Сайт полностью работает и без этого файла.
// Скрипт читает и пишет только текст (textContent, value) и не вставляет HTML.
(function () {
  "use strict";

  document.documentElement.classList.add("js");

  // Мобильное меню
  var header = document.querySelector(".site-header");
  var menuButton = document.querySelector(".menu-btn");
  if (header && menuButton) {
    menuButton.addEventListener("click", function () {
      var open = header.classList.toggle("open");
      menuButton.setAttribute("aria-expanded", String(open));
    });
  }

  // Выбор цвета ткани: подсвечиваем образец и запоминаем цвет в форме заявки
  var swatches = document.querySelectorAll(".sw[data-color]");
  swatches.forEach(function (button) {
    button.addEventListener("click", function () {
      swatches.forEach(function (other) { other.setAttribute("aria-pressed", "false"); });
      button.setAttribute("aria-pressed", "true");
      var colorField = document.querySelector('.inquiry input[name="color"]');
      if (colorField) colorField.value = button.dataset.color;
      showGallery(button.dataset.color);
    });
  });

  // Галерея фото: при выборе цвета показываем фото этого цвета. Если их нет —
  // перекрашиваемую галерею (data-recolor), а если нет и её — галерею со схемой (data-scheme).
  function showGallery(color) {
    var galleries = Array.prototype.slice.call(document.querySelectorAll(".gallery"));
    if (!galleries.length) return;
    var target = galleries.find(function (g) { return g.dataset.color === color; }) ||
      galleries.find(function (g) { return g.hasAttribute("data-recolor"); }) ||
      galleries.find(function (g) { return g.hasAttribute("data-scheme"); });
    galleries.forEach(function (g) { g.hidden = g !== target; });
    if (target && target.hasAttribute("data-recolor")) {
      paintGallery(target, target.dataset.color === color ? null : color);
    }
  }

  // Перекраска фото в браузере: ткань (белое на маске) получает выбранный цвет,
  // а светотень берётся из исходного фото. Готовые картинки хранятся как blob-адреса.
  // color = null возвращает исходные фото.
  function paintGallery(gallery, color) {
    gallery.dataset.paint = color || "";
    var note = document.querySelector(".recolor-note");
    if (note) note.hidden = !color;
    var mainImage = gallery.querySelector(".pd-image img");
    gallery.querySelectorAll(".thumbs a[data-mask]").forEach(function (link) {
      var thumb = link.querySelector("img");
      var ready = color ? recolored(link.href, link.dataset.mask, color) : Promise.resolve(link.href);
      ready.then(function (src) {
        if (gallery.dataset.paint !== (color || "")) return; // пока считали, выбрали другой цвет
        thumb.src = src;
        if (link.hasAttribute("aria-current")) mainImage.src = src;
      }).catch(function () {
        // Не удалось перекрасить: лучше показать схему, чем фото чужого цвета
        if (gallery.dataset.paint === (color || "")) showScheme(gallery);
      });
    });
  }

  function showScheme(gallery) {
    var scheme = gallery.querySelector('.thumbs a[data-kind="scheme"]');
    if (scheme) scheme.click();
  }

  var recolorCache = {};
  function recolored(photoUrl, maskUrl, color) {
    var key = photoUrl + " " + color;
    if (!recolorCache[key]) {
      recolorCache[key] = Promise.all([loadImage(photoUrl), loadImage(maskUrl)]).then(function (images) {
        return recolorToBlobUrl(images[0], images[1], color);
      });
      recolorCache[key].catch(function () { delete recolorCache[key]; });
    }
    return recolorCache[key];
  }

  function loadImage(url) {
    return new Promise(function (resolve, reject) {
      var image = new Image();
      image.onload = function () { resolve(image); };
      image.onerror = function () { reject(new Error("image: " + url)); };
      image.src = url;
    });
  }

  // Настройки подобраны по фото модели 1396 в жёлтом, оранжевом и красном цвете
  var RECOLOR_TONE = 0.55;      // ткань на фото в среднем темнее образца цвета
  var RECOLOR_CONTRAST = 0.85;  // светотень мягче, чтобы на светлых цветах не проступал шум JPEG
  var LUMA = [0.2126, 0.7152, 0.0722];

  function recolorToBlobUrl(photo, mask, color) {
    var width = photo.naturalWidth, height = photo.naturalHeight;
    var pixels = drawPixels(photo, width, height);
    var weights = drawPixels(mask, width, height);
    var data = pixels.data;

    // Средняя яркость ткани на исходном фото: от неё считаем, где ткань светлее или темнее
    var sum = 0, total = 0, i;
    for (i = 0; i < data.length; i += 4) {
      var weight = weights.data[i] / 255;
      if (weight) { sum += weight * luma(data, i); total += weight; }
    }
    if (!total) throw new Error("recolor: empty mask");
    var meanLuma = sum / total;

    var fabric = hexToLinear(color).map(function (c) { return c * RECOLOR_TONE; });

    for (i = 0; i < data.length; i += 4) {
      var alpha = weights.data[i] / 255;
      if (!alpha) continue;
      var shade = Math.pow(luma(data, i) / meanLuma, RECOLOR_CONTRAST);
      // На мягком краю маски часть пикселя — светлый фон. Не даём ему стать ярче
      // средней ткани, иначе вокруг силуэта появится светлый ореол.
      if (alpha < 1) shade = Math.min(shade, 1);
      for (var c = 0; c < 3; c++) {
        var source = TO_LINEAR[data[i + c]];
        data[i + c] = toSrgb(source * (1 - alpha) + fabric[c] * shade * alpha);
      }
    }

    var canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    canvas.getContext("2d").putImageData(pixels, 0, 0);
    return new Promise(function (resolve, reject) {
      canvas.toBlob(function (blob) {
        if (blob) resolve(URL.createObjectURL(blob)); else reject(new Error("recolor: toBlob"));
      }, "image/jpeg", 0.9);
    });
  }

  function drawPixels(image, width, height) {
    var canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    var context = canvas.getContext("2d", { willReadFrequently: true });
    context.drawImage(image, 0, 0, width, height);
    return context.getImageData(0, 0, width, height);
  }

  // Цвета считаем в линейном RGB: так смешивание и светотень выглядят естественно
  var TO_LINEAR = [];
  for (var v = 0; v < 256; v++) {
    var x = v / 255;
    TO_LINEAR[v] = x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
  }

  function toSrgb(linear) {
    var x = Math.min(Math.max(linear, 0), 1);
    x = x <= 0.0031308 ? x * 12.92 : 1.055 * Math.pow(x, 1 / 2.4) - 0.055;
    return Math.round(x * 255);
  }

  function luma(data, i) {
    return LUMA[0] * TO_LINEAR[data[i]] + LUMA[1] * TO_LINEAR[data[i + 1]] + LUMA[2] * TO_LINEAR[data[i + 2]];
  }

  function hexToLinear(color) {
    if (!/^#[0-9a-f]{6}$/i.test(color)) throw new Error("recolor: bad color " + color);
    return [1, 3, 5].map(function (start) { return TO_LINEAR[parseInt(color.substr(start, 2), 16)]; });
  }

  // Миниатюра открывает фото в большой рамке, а не отдельной страницей
  document.querySelectorAll(".thumbs a").forEach(function (link) {
    link.addEventListener("click", function (event) {
      event.preventDefault();
      var gallery = link.closest(".gallery");
      var frame = gallery.querySelector(".pd-image");
      var image = frame.querySelector("img");
      // Берём картинку миниатюры: в перекрашенной галерее это уже фото нужного цвета
      image.src = link.querySelector("img").src;
      image.alt = link.getAttribute("aria-label");
      frame.classList.toggle("full-photo", link.dataset.kind === "photo");
      gallery.querySelectorAll(".thumbs a").forEach(function (other) { other.removeAttribute("aria-current"); });
      link.setAttribute("aria-current", "true");
    });
  });

  // Кнопка «Запросить цену» раскрывает форму заявки и ставит курсор в первое поле
  document.querySelectorAll("[data-open-form]").forEach(function (link) {
    link.addEventListener("click", function (event) {
      var details = document.getElementById("request");
      if (!details) return;
      event.preventDefault();
      details.open = true;
      details.scrollIntoView({ block: "start" });
      var nameField = details.querySelector('input[name="name"]');
      if (nameField) nameField.focus({ preventScroll: true });
    });
  });

  // Форма заявки без серверного обработчика: собираем письмо и открываем почтовую программу
  document.querySelectorAll("form.inquiry").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var error = form.querySelector(".form-error");
      var phone = form.elements.phone.value.trim();
      var email = form.elements.email.value.trim();
      if (!phone && !email) {
        event.preventDefault();
        error.textContent = form.dataset.needContact;
        error.hidden = false;
        form.elements.phone.focus();
        return;
      }
      error.hidden = true;

      var mailto = form.dataset.mailto;
      if (!mailto) return; // настроен обработчик формы: браузер отправит её сам
      event.preventDefault();
      window.location.href = "mailto:" + mailto +
        "?subject=" + encodeURIComponent(form.dataset.subject) +
        "&body=" + encodeURIComponent(letterBody(form));
    });
  });

  // Поиск по каталогу: индекс index.json собирается при сборке сайта, фильтруем прямо в браузере.
  // Результаты строим через createElement и textContent, поэтому текст из индекса не может стать HTML.
  var searchForm = document.querySelector("form.search");
  if (searchForm) {
    var searchInput = searchForm.elements.q;
    var searchStatus = document.querySelector(".search-status");
    var searchResults = document.querySelector(".search-results");
    var searchIndex = [];

    var showResults = function () {
      var words = normalize(searchInput.value).split(" ").filter(Boolean);
      searchResults.textContent = "";
      if (!words.length) { searchStatus.textContent = ""; return; }
      var found = searchIndex.filter(function (entry) {
        var text = normalize(entry.name + " " + entry.title + " " + entry.category);
        return words.every(function (word) { return text.indexOf(word) !== -1; });
      });
      found.forEach(function (entry) { searchResults.appendChild(resultCard(entry)); });
      searchStatus.textContent = found.length
        ? searchForm.dataset.found.replace("{n}", found.length)
        : searchForm.dataset.empty;
    };

    var query = new URLSearchParams(window.location.search).get("q") || "";
    searchInput.value = query.slice(0, searchInput.maxLength);
    searchInput.focus();
    fetch(searchForm.dataset.index)
      .then(function (response) {
        if (!response.ok) throw new Error("search index: HTTP " + response.status);
        return response.json();
      })
      .then(function (entries) { searchIndex = entries; showResults(); })
      .catch(function () { searchStatus.textContent = searchForm.dataset.error; });

    searchInput.addEventListener("input", showResults);
    searchForm.addEventListener("submit", function (event) {
      event.preventDefault();
      // Запрос сохраняется в адресе, чтобы ссылкой на результаты можно было поделиться
      var url = new URL(window.location.href);
      url.searchParams.set("q", searchInput.value.trim());
      window.history.replaceState(null, "", url);
      showResults();
    });
  }

  // Строчные буквы, «ё» как «е», без лишних пробелов: «Куртка  Утеплённая» → «куртка утепленная»
  function normalize(text) {
    return text.toLowerCase().replace(/ё/g, "е").replace(/\s+/g, " ").trim();
  }

  // Карточка как в каталоге: картинка, номер модели и название
  function resultCard(entry) {
    var link = document.createElement("a");
    link.className = "item";
    link.href = entry.url;
    var frame = document.createElement("span");
    frame.className = entry.photo ? "ph full-photo" : "ph";
    var image = document.createElement("img");
    image.src = entry.image;
    image.alt = entry.name;
    image.loading = "lazy";
    image.decoding = "async";
    frame.appendChild(image);
    var info = document.createElement("span");
    info.className = "info";
    var name = document.createElement("b");
    name.textContent = entry.name;
    var title = document.createElement("span");
    title.textContent = entry.title;
    info.append(name, title);
    link.append(frame, info);
    return link;
  }

  // Текст письма: «Подпись поля: значение» для каждого заполненного поля
  function letterBody(form) {
    var lines = [];
    form.querySelectorAll("label > input, label > textarea, input[name=color]").forEach(function (field) {
      var value = field.value.trim();
      if (!value) return;
      var label = field.dataset.label || labelText(field.parentElement);
      lines.push(label + ": " + value);
    });
    return lines.join("\n");
  }

  function labelText(label) {
    // Подпись — текстовые узлы метки без значения самого поля
    var text = "";
    label.childNodes.forEach(function (node) {
      if (node.nodeType === Node.TEXT_NODE) text += node.textContent;
    });
    return text.trim();
  }
})();
