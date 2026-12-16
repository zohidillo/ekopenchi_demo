/* Line-item editor for document forms (sale, purchase): one table row per Django formset form.
 *
 * Markup contract (see templates/pages/documents/order/form.html):
 *   <table data-lines data-source="/api/..." data-prefix="form" [data-kind="warehouse|product"]
 *          [data-limit-stock] [data-price-field="purchase_price"]>
 *     <tbody> <tr class="line" data-index="N"> ... </tr> </tbody>
 *   </table>
 *   <template data-line-template> one <tr class="line"> with __i__ where the form index goes </template>
 *   #add-more button, [data-lines-total] [data-lines-count] outputs.
 *
 * Row parts: .line-search (text, no name), .line-product (hidden, name=<prefix>-N-product, data-price, data-stock),
 * .line-qty (name=<prefix>-N-quantity), optional .line-price input, .line-stock / .line-unit-price / .line-sum cells,
 * .line-remove button, .line-error text. Saved rows carry the formset id input; removing one adds <prefix>-N-DELETE.
 * A .line-error[data-server] (error from the server) stays until the row is edited.
 *
 * Keyboard: type to search all products (every category), ↑/↓ + Enter to pick, Enter in quantity adds the next row.
 * The table fires "lines:change" with {total, count} on every change.
 */
(function () {
    'use strict';

    function normalise(kind, raw) {
        if (kind === 'product') {
            const category = raw.category && raw.category.name ? raw.category.name + ' | ' : '';
            return {id: String(raw.id), label: category + raw.name, price: null, stock: null};
        }
        // warehouse list: "Category | Name | Measurement", quantity in stock, sell price
        return {
            id: String(raw.id),
            label: raw.name || (raw.product && raw.product.name) || String(raw.id),
            price: Number(raw.sell_price) || 0,
            stock: raw.quantity === undefined || raw.quantity === null ? null : Number(raw.quantity),
        };
    }

    function init(table) {
        const form = table.closest('form');
        const prefix = table.dataset.prefix || 'form';
        const kind = table.dataset.kind || 'warehouse';
        const limitStock = table.hasAttribute('data-limit-stock');
        const priceField = table.dataset.priceField || '';
        const tbody = table.tBodies[0];
        const template = document.querySelector('template[data-line-template]');
        const totalForms = document.getElementById(`id_${prefix}-TOTAL_FORMS`);
        const addButton = document.getElementById('add-more');
        const readOnly = table.hasAttribute('data-readonly');
        let catalogue = null;

        function loadCatalogue() {
            if (!catalogue) {
                catalogue = Ekopen.getJSON(table.dataset.source)
                    .then(data => (Array.isArray(data) ? data : data.results || []).map(raw => normalise(kind, raw)))
                    .catch(err => {
                        catalogue = null; // try again next time
                        if (err.data) Ekopen.showErrors(null, err.data);
                        throw err;
                    });
            }
            return catalogue;
        }

        const rows = () => Array.from(tbody.querySelectorAll('tr.line')).filter(r => !r.hidden);
        const productOf = row => row.querySelector('.line-product');

        function rowPrice(row) {
            const input = row.querySelector('.line-price');
            if (input) return Ekopen.parse(input.value);
            return Number(productOf(row).dataset.price) || 0;
        }

        function usedBy(productId, exceptRow) {
            return rows().find(r => r !== exceptRow && productOf(r).value === productId);
        }

        function setError(row, text) {
            const box = row.querySelector('.line-error');
            if (box) {
                box.textContent = text || '';
                box.classList.toggle('hidden', !text);
            }
        }

        // an error rendered by the server stays visible until the operator edits that row
        function clearServerError(row) {
            const box = row.querySelector('.line-error[data-server]');
            if (!box) return;
            delete box.dataset.server;
            row.querySelectorAll('.input-error').forEach(el => el.classList.remove('input-error'));
        }

        function validateRow(row, strict) {
            const qtyInput = row.querySelector('.line-qty');
            const priceInput = row.querySelector('.line-price');
            const product = productOf(row);
            const search = row.querySelector('.line-search');
            const qty = Ekopen.parse(qtyInput.value);
            const stock = product.dataset.stock === '' || product.dataset.stock === undefined ? null : Number(product.dataset.stock);
            let error = '';
            let bad = null;
            if (!product.value) {
                if (search && search.value.trim() && strict) {
                    error = gettext("Ro'yxatdan mahsulot tanlang");
                    bad = search;
                }
            } else if (limitStock && stock !== null && qty > stock) {
                error = Ekopen.formatMessage("Omborda faqat %(quantity)s bor", {quantity: Ekopen.fmt(stock, stock % 1 ? 2 : 0)});
                bad = qtyInput;
            } else if (strict && !(qty > 0)) {
                error = gettext("Miqdorni kiriting");
                bad = qtyInput;
            } else if (strict && priceInput && !(priceInput.value.trim() && Ekopen.parse(priceInput.value) >= 0)) {
                error = gettext("Narxni kiriting");  // purchase: the server would answer "Bu maydonni to'ldiring" after a reload
                bad = priceInput;
            }
            if (!bad && row.querySelector('.line-error[data-server]')) return null;
            qtyInput.classList.toggle('input-error', bad === qtyInput);
            if (priceInput) priceInput.classList.toggle('input-error', bad === priceInput);
            if (search) search.classList.toggle('input-error', bad === search);
            setError(row, error);
            return bad;
        }

        function recalc() {
            let total = 0;
            let count = 0;
            rows().forEach((row, i) => {
                const num = row.querySelector('.line-no');
                if (num) num.textContent = i + 1;
                const hasProduct = !!productOf(row).value;
                const sum = hasProduct ? Ekopen.parse(row.querySelector('.line-qty').value) * rowPrice(row) : 0;
                const sumCell = row.querySelector('.line-sum');
                if (sumCell) sumCell.textContent = hasProduct ? Ekopen.fmt(sum) : '—';
                if (hasProduct) {
                    total += sum;
                    count += 1;
                }
                validateRow(row, false);
            });
            document.querySelectorAll('[data-lines-total]').forEach(el => { el.textContent = Ekopen.fmt(total); });
            document.querySelectorAll('[data-lines-count]').forEach(el => { el.textContent = count; });
            const empty = document.querySelector('[data-lines-empty]');
            if (empty) empty.hidden = rows().length > 0;
            table.dispatchEvent(new CustomEvent('lines:change', {bubbles: true, detail: {total: total, count: count}}));
        }

        function applyProduct(row, item, fromServer) {
            if (!fromServer) clearServerError(row);
            const product = productOf(row);
            product.value = item.id;
            product.dataset.price = item.price === null ? '' : item.price;
            product.dataset.stock = item.stock === null ? '' : item.stock;
            row.querySelector('.line-search').value = item.label;
            const stockCell = row.querySelector('.line-stock');
            if (stockCell) stockCell.textContent = item.stock === null ? '—' : Ekopen.fmt(item.stock, item.stock % 1 ? 2 : 0);
            const unit = row.querySelector('.line-unit-price');
            if (unit) unit.textContent = item.price === null ? '—' : Ekopen.fmt(item.price);
            const qty = row.querySelector('.line-qty');
            if (!(Ekopen.parse(qty.value) > 0)) qty.value = 1;
            if (limitStock && item.stock !== null) qty.max = item.stock;
            qty.focus();
            recalc();
        }

        function wireRow(row) {
            const search = row.querySelector('.line-search');
            if (!search || search.dataset.wired) return;
            search.dataset.wired = '1';
            Ekopen.combo(search, {
                openOnFocus: true,
                pickDisabled: true,
                empty: gettext("Bunday mahsulot yo'q (yoki omborda qolmagan)"),
                load: q => loadCatalogue().then(items => {
                    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
                    const current = productOf(row).value;
                    // with the chosen product's name in the box, show the whole list again
                    const chosen = items.find(i => i.id === current);
                    const filter = chosen && chosen.label === q ? [] : words;
                    return items
                        .filter(i => filter.every(w => i.label.toLowerCase().includes(w)))
                        .slice(0, 60)
                        .map(i => {
                            const other = usedBy(i.id, row);
                            const bits = [];
                            if (other) bits.push(`${rows().indexOf(other) + 1}-qatorda bor`);
                            else {
                                if (i.stock !== null) bits.push(`${gettext("Qoldiq")}: ${Ekopen.fmt(i.stock, i.stock % 1 ? 2 : 0)}`);
                                if (i.price !== null) bits.push(Ekopen.fmt(i.price));
                            }
                            return Object.assign({}, i, {meta: bits.join(' · '), disabled: !!other});
                        });
                }),
                onPick: item => {
                    const other = usedBy(item.id, row);
                    if (other) {
                        // the same product twice is not allowed: go to the existing row instead
                        Ekopen.toast(Ekopen.formatMessage("Bu mahsulot %(row)s-qatorda bor. Miqdorini o'sha yerda o'zgartiring.",
                            {row: rows().indexOf(other) + 1}), 'warning');
                        if (!productOf(row).value) search.value = '';
                        other.querySelector('.line-qty').focus();
                        return;
                    }
                    applyProduct(row, item);
                },
            });
            // typing over a chosen product un-chooses it until a new one is picked
            search.addEventListener('input', () => {
                if (productOf(row).value) {
                    productOf(row).value = '';
                    const unit = row.querySelector('.line-unit-price');
                    if (unit) unit.textContent = '—';
                    const stockCell = row.querySelector('.line-stock');
                    if (stockCell) stockCell.textContent = '—';
                    recalc();
                }
            });
        }

        function addRow(focus) {
            if (!template || !totalForms) return null;
            const index = Number(totalForms.value) || 0;
            const holder = document.createElement('tbody');
            holder.innerHTML = template.innerHTML.replace(/__i__/g, index).trim();
            const row = holder.querySelector('tr');
            tbody.appendChild(row);
            totalForms.value = index + 1;
            wireRow(row);
            recalc();
            if (focus !== false) row.querySelector('.line-search').focus();
            return row;
        }

        // Unsaved rows are renumbered after the saved ones (INITIAL_FORMS) and TOTAL_FORMS follows: a gap in the
        // indexes would reach Django as a changed, empty form ("quantity: this field is required").
        function renumber() {
            if (!totalForms) return;
            const initial = Number((document.getElementById(`id_${prefix}-INITIAL_FORMS`) || {}).value) || 0;
            let next = initial;
            Array.from(tbody.querySelectorAll('tr.line')).forEach(row => {
                const old = Number(row.dataset.index);
                if (old < initial) return;
                if (old !== next) {
                    row.querySelectorAll(`[name^="${prefix}-${old}-"]`).forEach(el => {
                        el.name = el.name.replace(`${prefix}-${old}-`, `${prefix}-${next}-`);
                    });
                    row.dataset.index = next;
                }
                next += 1;
            });
            totalForms.value = next;
        }

        function removeRow(row) {
            const idInput = row.querySelector(`input[name="${prefix}-${row.dataset.index}-id"]`);
            if (idInput && idInput.value) {
                // saved row: keep it in the POST and let the formset delete it
                row.insertAdjacentHTML('beforeend',
                    `<td hidden><input type="hidden" name="${prefix}-${row.dataset.index}-DELETE" value="on"></td>`);
                row.hidden = true;
            } else {
                row.remove();
                renumber();
            }
            if (form) form.dataset.dirty = '1';
            recalc();
            const last = rows().pop();
            if (last) last.querySelector('.line-search, .line-qty').focus();
            else if (addButton) addButton.focus();
        }

        if (readOnly) {
            recalc();
            return;
        }

        rows().forEach(wireRow);

        // rows sent back after a server-side error carry only the product id: fill name, price and stock
        const unnamed = rows().filter(r => productOf(r).value && !r.querySelector('.line-search').value);
        if (unnamed.length) {
            loadCatalogue().then(items => {
                unnamed.forEach(row => {
                    const item = items.find(i => i.id === productOf(row).value);
                    if (!item) return;
                    const qty = row.querySelector('.line-qty').value;
                    applyProduct(row, item, true);
                    row.querySelector('.line-qty').value = qty;
                });
                recalc();
            }).catch(() => { /* names stay empty; the ids are still posted */ });
        }

        if (addButton) addButton.addEventListener('click', () => addRow(true));

        tbody.addEventListener('click', function (e) {
            const button = e.target.closest('.line-remove');
            if (button) removeRow(button.closest('tr.line'));
        });

        tbody.addEventListener('input', function (e) {
            if (e.target.matches('.line-qty, .line-price, .line-search')) clearServerError(e.target.closest('tr.line'));
            if (e.target.matches('.line-qty, .line-price')) recalc();
        });

        tbody.addEventListener('keydown', function (e) {
            const row = e.target.closest('tr.line');
            if (!row) return;
            if (e.key === 'Enter' && e.target.matches('.line-qty, .line-price')) {
                e.preventDefault();
                // quantity -> price (purchase) -> next row; a new row on the last one
                if (e.target.matches('.line-qty') && row.querySelector('.line-price')) {
                    row.querySelector('.line-price').focus();
                    return;
                }
                const all = rows();
                const next = all[all.indexOf(row) + 1];
                if (next) next.querySelector('.line-search').focus();
                else if (productOf(row).value) addRow(true);
            } else if (e.key === 'Delete' && e.ctrlKey) {
                e.preventDefault();
                removeRow(row);
            }
        });

        if (form) {
            // Enter in any single-line field never submits the form by accident
            form.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' && e.target.matches('input:not([type=submit]):not([type=button])')) {
                    e.preventDefault();
                }
            });

            form.addEventListener('submit', function (e) {
                // an untouched new row would reach the formset as "quantity: this field is required"
                rows().forEach(row => {
                    const saved = row.querySelector(`input[name="${prefix}-${row.dataset.index}-id"]`);
                    const search = row.querySelector('.line-search');
                    if (!productOf(row).value && !(saved && saved.value) && !(search && search.value.trim())) {
                        row.remove();
                    }
                });
                renumber();
                recalc();
                let firstBad = null;
                const seen = new Set();
                rows().forEach(row => {
                    const bad = validateRow(row, true);
                    const value = productOf(row).value;
                    if (value && seen.has(value)) {
                        setError(row, gettext("Bu mahsulot allaqachon tanlangan"));
                        firstBad = firstBad || row.querySelector('.line-search');
                    }
                    if (value) seen.add(value);
                    firstBad = firstBad || bad;
                });
                if (!firstBad && !rows().some(r => productOf(r).value)) {
                    Ekopen.toast(gettext("Kamida bitta mahsulot qo'shing"), 'warning');
                    e.preventDefault();
                    e.stopImmediatePropagation();
                    const row = addRow(false);
                    if (row) {
                        Ekopen.revealField(row.querySelector('.line-search'));  // the phone sheet must not cover it
                        row.querySelector('.line-search').focus();
                    }
                    return;
                }
                if (firstBad) {
                    e.preventDefault();
                    e.stopImmediatePropagation();
                    Ekopen.revealField(firstBad);  // closes the phone sheet and scrolls the line to the middle
                    firstBad.focus();
                    Ekopen.toast(gettext("Qatorlardagi xatolarni tuzating"), 'error');
                }
            });
        }

        // price input names follow the formset: <prefix>-N-<priceField>
        if (priceField) table.dataset.priceName = priceField;

        recalc();
        if (!rows().length && table.hasAttribute('data-autostart')) addRow(false);

        table.linesApi = {addRow: addRow, recalc: recalc, rows: rows};
    }

    function start() {
        document.querySelectorAll('table[data-lines]').forEach(init);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
