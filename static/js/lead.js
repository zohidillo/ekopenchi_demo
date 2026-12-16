/* "Call me back" forms (templates/public/partials/lead_form.html): the home page's "Aloqa", every work page and the
 * calculator's dialog. Without JS a form posts normally (/ariza/ -> /ariza/rahmat/); with JS it goes by fetch as JSON
 * and the success text replaces it in place. The phone is shown as "+998 90 123 45 67" while typing and sent as
 * digits only. The calculator's dialog (a native <dialog>: Esc closes it, focus returns to the button) shows the
 * model, the size, the price and a copy of the drawing, and sends the construction of calc.js (root.calcNow()); after
 * a success the dialog keeps the success text until the drawing changes again ("calc:change"). No libraries. */
(function () {
  'use strict';
  var NAME = 'Ismingizni yozing.', PHONE = "Telefon raqamini +998 90 123 45 67 ko'rinishida kiriting.";
  var GENERAL = "Yuborib bo'lmadi. Sahifani yangilab, qaytadan urinib ko'ring.";
  var OFFLINE = "Internet yo'q. Qaytadan urinib ko'ring yoki qo'ng'iroq qiling: ";

  /* the 9 local digits: "+998 90 123 45 67", "998901234567" and "90 123 45 67" give "901234567" */
  function local(value) {
    var text = String(value || ''), d = text.replace(/\D/g, '');
    if ((text.trim()[0] === '+' || d.length > 9) && d.indexOf('998') === 0) d = d.slice(3);
    return d.slice(0, 9);
  }
  function pretty(d) {
    if (!d) return '';
    var parts = [d.slice(0, 2), d.slice(2, 5), d.slice(5, 7), d.slice(7, 9)].filter(Boolean);
    return '+998 ' + parts.join(' ');
  }

  function setError(form, field, text) {
    var box = form.querySelector('[data-error-for="' + field + '"]'), input = form.elements[field];
    if (box) box.textContent = text || '';
    if (input && input.setAttribute) {
      if (text) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid');
    }
  }
  function alertText(form, text) {
    var box = form.querySelector('[data-lead-alert]');
    box.textContent = text || '';
    box.hidden = !text;
  }
  function phoneOf(form) {
    var link = form.parentNode.querySelector('[data-lead-done] a[href^="tel:"]');
    return link ? pretty(local(link.getAttribute('href'))) : '';
  }

  function check(form) {
    var name = form.elements.name.value.trim(), ok = true, first = null;
    setError(form, 'name', name.length >= 2 ? '' : NAME);
    setError(form, 'phone', local(form.elements.phone.value).length === 9 ? '' : PHONE);
    setError(form, 'comment', '');
    ['name', 'phone'].forEach(function (field) {
      if (form.elements[field].hasAttribute('aria-invalid')) { ok = false; first = first || form.elements[field]; }
    });
    if (first) first.focus();
    return ok;
  }

  function send(form, extra, done) {
    var data = {}, button = form.querySelector('[data-lead-submit]'), label = button.textContent;
    alertText(form, '');
    if (!check(form)) return;
    new FormData(form).forEach(function (value, key) { if (key !== 'csrfmiddlewaretoken') data[key] = value; });
    data.phone = '998' + local(data.phone);
    Object.keys(extra || {}).forEach(function (key) { data[key] = extra[key]; });
    button.disabled = true;
    button.textContent = 'Yuborilmoqda…';
    fetch(form.getAttribute('action'), {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': form.elements.csrfmiddlewaretoken.value},
      body: JSON.stringify(data)
    }).then(function (response) {
      return response.json().catch(function () { return {}; });
    }).then(function (answer) {
      if (answer.ok) return done();
      var field = answer.field;
      if (field && form.elements[field] && field !== 't') {
        setError(form, field, answer.error);
        form.elements[field].focus();
      } else alertText(form, answer.error || GENERAL);
    }).catch(function () {
      alertText(form, OFFLINE + phoneOf(form));
    }).then(function () {
      button.disabled = false;
      button.textContent = label;
    });
  }

  function showDone(form, yes) {
    var doneBox = form.parentNode.querySelector('[data-lead-done]');
    form.hidden = yes;
    doneBox.hidden = !yes;
    if (yes) doneBox.focus();
  }

  var dialog = document.querySelector('[data-lead-dialog]'), opener = document.querySelector('[data-lead-open]');
  var calc = document.querySelector('[data-calc]');

  document.querySelectorAll('[data-lead-form]').forEach(function (form) {
    var phone = form.elements.phone;
    phone.addEventListener('input', function () {
      if (phone.selectionStart === phone.value.length) phone.value = pretty(local(phone.value));
    });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var inDialog = dialog && dialog.contains(form), now = inDialog && calc.calcNow ? calc.calcNow() : null;
      var extra = now ? {construction: now.c, template_name: now.name} : null;
      send(form, extra, function () {
        showDone(form, true);
        if (inDialog) opener.textContent = 'Ariza yuborildi';
      });
    });
  });

  if (!dialog || !opener || !calc || typeof dialog.showModal !== 'function') return;
  var M = window.CalcModel, openLabel = opener.textContent, form = dialog.querySelector('[data-lead-form]');

  opener.addEventListener('click', function () {
    var now = calc.calcNow(), c = now.c, svg = dialog.querySelector('[data-lead-svg]');
    var d = window.CalcDraw.draw(c, Math.max(c.width / 150, c.height / 110), {thumb: true});
    dialog.querySelector('[data-lead-model]').textContent = now.name || M.KINDS[c.kind];
    dialog.querySelector('[data-lead-size]').textContent = M.cm(c.width) + ' × ' + M.cm(c.height) + ' sm · ' + c.qty + ' dona';
    dialog.querySelector('[data-lead-price]').textContent = calc.getAttribute('data-calc-state') === 'ok' ?
      calc.querySelector('[data-calc-price]').textContent : 'Narx aniqlanmagan';
    svg.setAttribute('viewBox', d.viewBox);
    svg.innerHTML = d.markup;
    dialog.showModal();
    if (form.hidden) dialog.querySelector('[data-lead-done]').focus(); else form.elements.name.focus();
  });
  dialog.querySelector('[data-lead-close]').addEventListener('click', function () { dialog.close(); });
  dialog.addEventListener('close', function () { opener.focus(); });
  calc.addEventListener('calc:change', function () {
    if (!form.hidden) return;
    opener.textContent = openLabel;
    showDone(form, false);
  });
}());
