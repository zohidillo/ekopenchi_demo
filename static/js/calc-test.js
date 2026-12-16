/* "Sayt -> Kalkulyator -> Sinab ko'rish" (admin only): the breakdown of every answer of the admin estimate endpoint
 * (POST /site/calculator/estimate/), taken from the "calc:price" event calc.js fires on [data-calc]. The public page
 * never loads this file and its endpoint never sends these fields. */
(function () {
  'use strict';
  var root = document.querySelector('[data-calc]');
  var body = document.querySelector('[data-calc-breakdown]');
  var summary = document.querySelector('[data-calc-summary]');
  if (!root || !body) return;

  function esc(text) { return window.Ekopen ? Ekopen.escape(String(text)) : String(text); }
  function money(v) { return v === null || v === undefined ? '—' : Number(v).toLocaleString('ru-RU').replace(/ /g, ' '); }
  function cell(value, rows) {
    return '<td class="num"' + (rows > 1 ? ' rowspan="' + rows + '"' : '') + '>' + value + '</td>';
  }

  root.addEventListener('calc:price', function (e) {
    var data = e.detail || {};
    if (!data.lines) {
      var why = data.missing && data.missing.length ? "Narxi yo'q materiallar: " + data.missing.join(', ')
        : data.error || "Bu tur uchun faol material yo'q.";
      body.innerHTML = '<tr><td colspan="8" class="text-warning">' + esc(why) + '</td></tr>';
      if (summary) summary.innerHTML = '';
      return;
    }
    body.innerHTML = data.lines.map(function (line) {
      var rows = line.parts.length;
      return line.parts.map(function (part, i) {
        var quantity = part.quantity + (part.factor !== '1.000' ? ' × ' + part.factor : '');
        var shared = i ? '' : cell(line.unit_length_m ? line.unit_length_m + ' m' : '—', rows) +
          cell(line.pieces === null ? '—' : line.pieces, rows) + cell(money(line.unit_price), rows) +
          cell(money(line.cost), rows);
        return '<tr><td>' + esc(part.name) + '<div class="field-hint">' + esc(part.key_label) + '</div></td>' +
          cell(quantity, 1) + cell(part.waste_percent + '%', 1) + cell(part.raw_total, 1) + shared + '</tr>';
      }).join('');
    }).join('');
    if (summary) {
      summary.innerHTML = [
        ['Tannarx', money(data.subtotal) + " so'm"],
        ['Ustama (' + data.markup_percent + '%)', money(data.markup_amount) + " so'm"],
        ['Jami', money(data.total) + " so'm"],
        ['Yaxlitlangan narx', '<span data-calc-final>' + esc(data.price_text) + '</span>']
      ].map(function (row) { return '<div><dt>' + row[0] + '</dt><dd>' + row[1] + '</dd></div>'; }).join('');
    }
  });
}());
