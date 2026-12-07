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
    });
  });

  // Кнопки «Запросить цену» и «Оптовый заказ» раскрывают форму и выбирают тип заказчика
  document.querySelectorAll("[data-open-form]").forEach(function (link) {
    link.addEventListener("click", function (event) {
      var details = document.getElementById("request");
      if (!details) return;
      event.preventDefault();
      details.open = true;
      var radios = details.querySelectorAll('input[name="who"]');
      var index = link.dataset.openForm === "wholesale" ? 1 : 0;
      if (radios[index]) radios[index].checked = true;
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

  // Текст письма: «Подпись поля: значение» для каждого заполненного поля
  function letterBody(form) {
    var lines = [];
    var who = form.querySelector('input[name="who"]:checked');
    if (who) lines.push(form.querySelector("legend").textContent.trim() + ": " + who.value);
    form.querySelectorAll("label > input:not([type=radio]), label > textarea, input[name=color]").forEach(function (field) {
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
