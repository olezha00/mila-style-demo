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

  // Выбор цвета: в каждой категории (основная ткань, отделка…) выбран один цвет.
  // Выбранные цвета вместе дают комбинацию: показываем её фото и записываем её в форму заявки.
  var colorGroups = document.querySelectorAll(".color-group");
  colorGroups.forEach(function (group) {
    var swatches = group.querySelectorAll(".sw[data-color]");
    swatches.forEach(function (button) {
      button.addEventListener("click", function () {
        swatches.forEach(function (other) { other.setAttribute("aria-pressed", "false"); });
        button.setAttribute("aria-pressed", "true");
        var colorField = document.querySelector('.inquiry input[name="color"]');
        if (colorField) colorField.value = selectedColors().map(function (choice) {
          return choice.group + ": " + choice.color;
        }).join("; ");
        showGallery(selectedColors().map(function (choice) {
          return choice.color.replace("#", "");
        }).join("-"));
      });
    });
  });

  // [{group: название категории, color: "#rrggbb"}] по порядку категорий
  function selectedColors() {
    return Array.prototype.map.call(colorGroups, function (group) {
      var pressed = group.querySelector('.sw[aria-pressed="true"]');
      return { group: group.dataset.name, color: pressed ? pressed.dataset.color : "" };
    });
  }

  // Галерея фото: показываем фото выбранной комбинации цветов («006666-ff9933»),
  // а если их нет — галерею с техническим рисунком (data-scheme)
  function showGallery(key) {
    var galleries = document.querySelectorAll(".gallery");
    if (!galleries.length) return;
    var match = Array.prototype.some.call(galleries, function (g) { return g.dataset.colors === key; });
    galleries.forEach(function (g) {
      g.hidden = match ? g.dataset.colors !== key : !g.hasAttribute("data-scheme");
    });
  }

  // Показать в большой рамке галереи фото, на которое ведёт миниатюра
  function showPhoto(link) {
    var gallery = link.closest(".gallery");
    var frame = gallery.querySelector(".pd-image");
    var image = frame.querySelector("img");
    image.src = link.href;
    image.alt = link.getAttribute("aria-label");
    frame.classList.toggle("full-photo", link.dataset.kind === "photo");
    gallery.querySelectorAll(".thumbs a").forEach(function (other) { other.removeAttribute("aria-current"); });
    link.setAttribute("aria-current", "true");
  }

  // Соседнее фото галереи: step = -1 (назад) или 1 (вперёд), по кругу.
  // Возвращает миниатюру нового фото.
  function stepPhoto(gallery, step) {
    var links = Array.prototype.slice.call(gallery.querySelectorAll(".thumbs a"));
    var current = links.indexOf(gallery.querySelector(".thumbs a[aria-current]"));
    var next = links[(current + step + links.length) % links.length];
    showPhoto(next);
    // Скринридер зачитает подпись нового фото
    var status = gallery.querySelector(".pd-image [aria-live]");
    if (status) status.textContent = next.getAttribute("aria-label");
    return next;
  }

  // Миниатюра открывает фото в большой рамке, а не отдельной страницей
  document.querySelectorAll(".thumbs a").forEach(function (link) {
    link.addEventListener("click", function (event) {
      event.preventDefault();
      showPhoto(link);
    });
  });

  // Кнопки «назад/вперёд», стрелки клавиатуры и свайп по фото.
  // Кнопки есть в разметке только у галерей, где больше одного фото.
  document.querySelectorAll(".gallery").forEach(function (gallery) {
    var buttons = gallery.querySelectorAll(".gnav");
    if (!buttons.length) return;
    buttons.forEach(function (button) {
      button.hidden = false;
      button.addEventListener("click", function () {
        stepPhoto(gallery, Number(button.dataset.step));
      });
    });

    // Стрелки влево/вправо, когда фокус на кнопке листания или миниатюре
    gallery.addEventListener("keydown", function (event) {
      var step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (!step || !event.target.closest(".gnav, .thumbs a")) return;
      event.preventDefault();
      var next = stepPhoto(gallery, step);
      if (event.target.closest(".thumbs a")) next.focus(); // фокус идёт за выбранной миниатюрой
    });

    // Свайп по большому фото на телефоне: горизонтальный жест длиннее 40px
    var frame = gallery.querySelector(".pd-image");
    var startX = null, startY = null;
    frame.addEventListener("touchstart", function (event) {
      startX = event.touches[0].clientX;
      startY = event.touches[0].clientY;
    }, { passive: true });
    frame.addEventListener("touchend", function (event) {
      if (startX === null) return;
      var dx = event.changedTouches[0].clientX - startX;
      var dy = event.changedTouches[0].clientY - startY;
      startX = null;
      if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) stepPhoto(gallery, dx < 0 ? 1 : -1);
    }, { passive: true });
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
