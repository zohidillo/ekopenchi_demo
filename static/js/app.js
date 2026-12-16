/* Ekopen CRM - shared UI behaviour (no dependencies, works offline).
 *
 *   Ekopen.toast(text, type)        toast in the top-right corner (type: info|success|warning|error)
 *   Ekopen.confirm(text, options)   DaisyUI dialog instead of window.confirm, returns a Promise<boolean>
 *   Ekopen.fmt(number, digits)      "1,234,567.00" - the same format as Django's floatformat|intcomma
 *   Ekopen.parse(text)              "1,234.50" -> 1234.5
 *   Ekopen.getCookie(name)
 *   Ekopen.combo(input, options)    type-ahead select (see below)
 *   Ekopen.searchCustomers(text)    customers matching every typed word (name, surname, phone), debtors first
 *   Ekopen.getJSON(url)             GET -> Promise<data>; rejects with an Error carrying .status and .data (the API error)
 *   Ekopen.postJSON(url, body)      POST with the CSRF token -> Promise<{ok, status, data}>
 *   Ekopen.showErrors(scope, data)  puts an API error {"detail", "fields": {name: [..]}} under the fields + toast
 *   Ekopen.clearErrors(scope)       removes what showErrors added
 *   Ekopen.quickCustomer(prefill)   "Yangi haridor" dialog -> Promise<{id, name, phone, debt, existing} | null>
 *   Ekopen.setTheme('light'|'dark'|'system')   switches without a reload, saves to CustomUser.theme
 *   Ekopen.chartTheme(Chart)        colours of the current theme for Chart.js (also sets Chart.defaults);
 *                                   pages redraw on the "ekopen:theme" event
 *   Ekopen.alpha(color, 0.15)       the same colour with an alpha
 *   Ekopen.revealField(el)          opens the phone bottom sheet ([data-sheet]) that hides el, so el can take focus
 *                                   (closes another open sheet that would cover it) and scrolls el to the middle
 *   Ekopen.submitter(event)         the button that submitted the form (SubmitEvent.submitter or the last pressed one)
 *   Ekopen.submit(form, button)     submits again as if `button` was pressed (form.requestSubmit or a fallback)
 *
 * Page hooks (plain HTML attributes, nothing to initialise):
 *   data-confirm="Text"             on <a>, <button> or <form>: asks before navigating/submitting
 *   data-dirty-guard                on <form>: warns before leaving the page with unsaved changes
 *   data-search                     on an <input>: "/" focuses it
 *   data-rail-toggle                button that collapses the sidebar to an icon rail (remembered;
 *                                   the default below 1440 px is the rail)
 *   data-cmd-open                   button that opens the command palette (also Ctrl+K)
 *   data-topbar-title               phone top bar: filled with the page name (<title> without " | Ekopen CRM")
 *   details[data-phone-closed]      a section that starts closed below md (open on md+)
 *   data-theme-toggle               button that switches light <-> dark (sun / moon icon chosen by CSS)
 * Every POST form shows a spinner on the button that submitted it and cannot be sent twice.
 */
(function () {
    'use strict';

    const store = {
        get(key, fallback) {
            try {
                const value = window.localStorage.getItem(key);
                return value === null ? fallback : JSON.parse(value);
            } catch (e) {
                return fallback;
            }
        },
        set(key, value) {
            try {
                window.localStorage.setItem(key, JSON.stringify(value));
            } catch (e) {
                /* private window or storage blocked: the feature simply is not remembered */
            }
        },
        getRaw(key) {
            try {
                return window.localStorage.getItem(key);
            } catch (e) {
                return null;
            }
        },
        setRaw(key, value) {
            try {
                window.localStorage.setItem(key, value);
            } catch (e) {
                /* not remembered in this browser; the server value still applies after login */
            }
        },
    };

    function escapeHtml(text) {
        return String(text == null ? '' : text)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function formatMessage(message, values) {
        return gettext(message).replace(/%\(([^)]+)\)s/g, (_, name) => String(values[name] ?? ''));
    }

    function fmt(number, digits) {
        const d = digits === undefined ? 2 : digits;
        const n = Number(number) || 0;
        const locale = document.documentElement.hasAttribute('data-erp-demo') ? document.documentElement.lang : 'en-US';
        return n.toLocaleString(locale, {minimumFractionDigits: d, maximumFractionDigits: d});
    }

    function parse(text) {
        if (typeof text === 'number') return text;
        const ungrouped = String(text || '').replace(/\s/g, '');
        const localDecimal = document.documentElement.hasAttribute('data-erp-demo') &&
            /^-?\d+,\d{1,2}$/.test(ungrouped);
        const normalized = localDecimal ? ungrouped.replace(',', '.') : ungrouped.replace(/,/g, '');
        const n = parseFloat(normalized.replace(/[^\d.-]/g, ''));
        return isNaN(n) ? 0 : n;
    }

    function getCookie(name) {
        const match = document.cookie.split(';').map(c => c.trim()).find(c => c.startsWith(name + '='));
        return match ? decodeURIComponent(match.substring(name.length + 1)) : null;
    }

    /* ---------------- toast ---------------- */
    const TOAST_CLASS = {info: 'alert-info', success: 'alert-success', warning: 'alert-warning', error: 'alert-error'};
    const TOAST_ICON = {
        info: 'bi-info-circle', success: 'bi-check-circle', warning: 'bi-exclamation-triangle', error: 'bi-x-circle'
    };

    function toastRoot() {
        let root = document.getElementById('toast-root');
        if (!root) {
            root = document.createElement('div');
            root.id = 'toast-root';
            root.className = 'toast toast-top toast-end z-[100] w-full max-w-md';
            root.setAttribute('aria-live', 'polite');
            document.body.appendChild(root);
        }
        return root;
    }

    function toast(text, type, timeout) {
        const kind = TOAST_CLASS[type] ? type : 'info';
        const el = document.createElement('div');
        el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
        el.className = `alert ${TOAST_CLASS[kind]} items-start py-2.5 text-sm shadow-lg`;
        el.innerHTML = `<i class="bi ${TOAST_ICON[kind]} mt-0.5"></i>
            <div class="flex-1 whitespace-pre-line">${escapeHtml(text)}</div>
            <button type="button" class="btn btn-ghost btn-xs btn-circle" aria-label="${gettext("Yopish")}">✕</button>`;
        el.querySelector('button').addEventListener('click', () => el.remove());
        toastRoot().appendChild(el);
        const ms = timeout === undefined ? (kind === 'error' ? 9000 : 4500) : timeout;
        if (ms > 0) setTimeout(() => el.remove(), ms);
        return el;
    }

    /* ---------------- confirm dialog ----------------
     * #confirm-dialog comes from widgets/confirm_dialog.html (included by base.html). A page without it gets
     * the same DaisyUI dialog built here, so the browser's own confirmation window is never used.
     */
    function confirmDialogElement() {
        let dialog = document.getElementById('confirm-dialog');
        if (dialog) return dialog;
        dialog = document.createElement('dialog');
        dialog.id = 'confirm-dialog';
        dialog.className = 'modal modal-bottom sm:modal-middle';
        dialog.setAttribute('aria-labelledby', 'confirm-dialog-title');
        dialog.innerHTML = `<div class="modal-box max-w-sm">
                <h3 id="confirm-dialog-title" class="flex items-center gap-2 font-semibold">
                    <i class="bi bi-exclamation-triangle text-warning"></i> Tasdiqlang
                </h3>
                <p class="py-3 text-sm" data-confirm-text></p>
                <div class="modal-action mt-2 max-sm:flex-col-reverse max-sm:items-stretch">
                    <button type="button" class="btn btn-sm btn-ghost" data-confirm-cancel>${gettext("Bekor qilish")}</button>
                    <button type="button" class="btn btn-sm btn-error" data-confirm-ok>${gettext("Ha")}</button>
                </div>
            </div>
            <form method="dialog" class="modal-backdrop" novalidate><button>${gettext("yopish")}</button></form>`;
        document.body.appendChild(dialog);
        return dialog;
    }

    function confirmDialog(text, options) {
        const opts = Object.assign({ok: 'Ha, davom etish', cancel: gettext("Bekor qilish"), danger: true}, options || {});
        const dialog = confirmDialogElement();
        dialog.querySelector('[data-confirm-text]').textContent = text;
        const ok = dialog.querySelector('[data-confirm-ok]');
        const cancel = dialog.querySelector('[data-confirm-cancel]');
        ok.textContent = opts.ok;
        cancel.textContent = opts.cancel;
        ok.className = `btn btn-sm ${opts.danger ? 'btn-error' : 'btn-primary'}`;
        return new Promise(resolve => {
            function finish(result) {
                ok.removeEventListener('click', onOk);
                cancel.removeEventListener('click', onCancel);
                dialog.removeEventListener('close', onClose);
                if (dialog.open) dialog.close();
                resolve(result);
            }
            function onOk() { finish(true); }
            function onCancel() { finish(false); }
            function onClose() { finish(false); }
            ok.addEventListener('click', onOk);
            cancel.addEventListener('click', onCancel);
            dialog.addEventListener('close', onClose);
            dialog.showModal();
            cancel.focus();
        });
    }

    document.addEventListener('click', function (event) {
        const trigger = event.target.closest('a[data-confirm], button[data-confirm]');
        if (!trigger || trigger.dataset.confirmed === '1') return;
        event.preventDefault();
        event.stopImmediatePropagation();
        confirmDialog(trigger.dataset.confirm).then(yes => {
            if (!yes) return;
            if (trigger.tagName === 'A') {
                window.location.href = trigger.href;
            } else {
                trigger.dataset.confirmed = '1';
                trigger.click();
                delete trigger.dataset.confirmed;
            }
        });
    }, true);

    /* ---------------- forms: loading state, double submit, unsaved changes ---------------- */
    let leavingOnPurpose = false;

    // SubmitEvent.submitter is missing in Safari < 15.4 and old Android WebViews: remember the pressed button, so the
    // page checks ("Sotuvni yakunlash" needs a customer) run there too instead of being skipped
    document.addEventListener('click', function (event) {
        const button = event.target.closest && event.target.closest('button[type=submit], input[type=submit]');
        if (button && button.form) button.form.lastSubmitter = button;
    }, true);

    function submitter(event) {
        return event.submitter || (event.target && event.target.lastSubmitter) || null;
    }

    // after a confirm dialog: submit as if `button` was pressed. Safari < 16 has no requestSubmit: the button's
    // name/value go in a hidden input and form.submit() skips the submit handlers (the checks already ran)
    function submit(form, button) {
        if (form.requestSubmit) {
            form.requestSubmit(button || undefined);
            return;
        }
        if (button && button.name) {
            const input = document.createElement('input');
            input.type = 'hidden';
            input.name = button.name;
            input.value = button.value;
            form.appendChild(input);
        }
        leavingOnPurpose = true;
        form.dataset.submitting = '1';
        form.submit();
    }

    document.addEventListener('submit', function (event) {
        const form = event.target;
        if (form.dataset.confirm && form.dataset.confirmed !== '1') {
            event.preventDefault();
            confirmDialog(form.dataset.confirm).then(yes => {
                if (!yes) return;
                form.dataset.confirmed = '1';
                submit(form, submitter(event));
            });
            return;
        }
        if (event.defaultPrevented || (form.method || '').toLowerCase() !== 'post') return;
        if (form.dataset.submitting === '1') {
            event.preventDefault();
            return;
        }
        form.dataset.submitting = '1';
        leavingOnPurpose = true;
        const button = submitter(event);
        if (button) {
            // keep name/value of the pressed button in the POST: disable only after the browser read it
            setTimeout(() => {
                button.classList.add('btn-disabled');
                button.setAttribute('aria-busy', 'true');
                if (!button.querySelector('.loading')) {
                    button.insertAdjacentHTML('afterbegin', '<span class="loading loading-spinner loading-xs"></span>');
                }
            }, 0);
        }
    });

    // a page restored from the back/forward cache must be usable again
    window.addEventListener('pageshow', function () {
        leavingOnPurpose = false;
        document.querySelectorAll('form[data-submitting]').forEach(form => {
            delete form.dataset.submitting;
            form.querySelectorAll('[aria-busy]').forEach(button => {
                button.classList.remove('btn-disabled');
                button.removeAttribute('aria-busy');
                button.querySelectorAll('.loading').forEach(s => s.remove());
            });
        });
    });

    function isDirty() {
        return !!document.querySelector('form[data-dirty-guard][data-dirty="1"]');
    }

    document.addEventListener('input', function (event) {
        const form = event.target.closest && event.target.closest('form[data-dirty-guard]');
        if (form) form.dataset.dirty = '1';
    });
    document.addEventListener('change', function (event) {
        const form = event.target.closest && event.target.closest('form[data-dirty-guard]');
        if (form) form.dataset.dirty = '1';
    });
    window.addEventListener('beforeunload', function (event) {
        if (!leavingOnPurpose && isDirty()) {
            event.preventDefault();
            event.returnValue = '';
        }
    });

    // selecting the whole number on focus: typing "5" replaces "0.00" instead of making "0.005"
    document.addEventListener('focusin', function (event) {
        const el = event.target;
        if (el.matches && el.matches('input[type="number"]:not([readonly])')) {
            setTimeout(() => { try { el.select(); } catch (e) { /* not selectable */ } }, 0);
        }
    });

    /* ---------------- sidebar rail ---------------- */
    // below 1440 px the rail is the default (templates/base.html); only the user's own toggle is remembered
    function setRail(on, remember) {
        document.documentElement.dataset.rail = on ? '1' : '0';
        if (remember) store.set(document.documentElement.dataset.preferencePrefix + 'rail', on);
        document.querySelectorAll('[data-rail-toggle]').forEach(b => b.setAttribute('aria-pressed', on ? 'true' : 'false'));
    }

    document.addEventListener('click', function (event) {
        if (event.target.closest('[data-rail-toggle]')) {
            setRail(document.documentElement.dataset.rail !== '1', true);
        }
    });

    // in rail mode the item names are hidden: show them as native tooltips
    function titleSidebarLinks() {
        document.querySelectorAll('.sidebar .menu a, .sidebar .menu summary').forEach(el => {
            if (!el.title) {
                const label = el.querySelector('.rail-hide');
                if (label) el.title = label.textContent.trim();
            }
        });
    }

    /* ---------------- online / offline ---------------- */
    function refreshNetStatus() {
        const badge = document.getElementById('net-status');
        if (badge) badge.classList.toggle('hidden', navigator.onLine);
    }

    window.addEventListener('online', refreshNetStatus);
    window.addEventListener('offline', refreshNetStatus);

    /* ---------------- drawer (sidebar below 1024 px) ---------------- */
    const drawerToggle = document.querySelector('[data-drawer-toggle]');
    const drawer = document.getElementById('sidebarMenu');
    if (drawerToggle && drawer) {
        drawerToggle.addEventListener('click', () => drawer.click());
        drawer.addEventListener('change', () => drawerToggle.setAttribute('aria-expanded', String(drawer.checked)));
        document.addEventListener('keydown', event => {
            if (event.key === 'Escape' && drawer.checked) {
                drawer.click();
                drawerToggle.focus();
            }
        });
        document.addEventListener('click', event => {
            if (drawer.checked && event.target.closest('.drawer-side a[href]')) drawer.click();
        });
    }

    /* ---------------- phone bottom sheets, filter count, sort select ---------------- */
    // [data-sheet-open="id"] opens #id (.filter-sheet: inline on md+, a bottom sheet on phones); [data-sheet-close],
    // Esc or a tap outside closes it. [data-filter-count="id"]: badge with the number of filled fields in #id.
    // select[data-sort-select]: the options are URLs, choosing one opens it.
    function toggleSheet(sheet, open) {
        if (!sheet) return;
        sheet.classList.toggle('is-open', open);
        document.querySelectorAll(`[data-sheet-open="${sheet.id}"]`).forEach(b => b.setAttribute('aria-expanded', open ? 'true' : 'false'));
        if (open) (sheet.querySelector('[data-sheet-close]') || sheet).focus();
    }
    document.addEventListener('click', function (event) {
        const opener = event.target.closest('[data-sheet-open]');
        if (opener) {
            event.preventDefault();
            const sheet = document.getElementById(opener.dataset.sheetOpen);
            toggleSheet(sheet, !(sheet && sheet.classList.contains('is-open')));
            return;
        }
        const step = event.target.closest('.qty-step > [data-step]');
        if (step) {
            // phone - / + next to a quantity: the same input event the page listens to
            const input = step.parentElement.querySelector('input');
            const min = input.min === '' ? -Infinity : Number(input.min);
            const max = input.max === '' ? Infinity : Number(input.max);
            const value = Math.min(max, Math.max(min, Math.round((parse(input.value) + Number(step.dataset.step)) * 100) / 100));
            input.value = value;
            input.dispatchEvent(new Event('input', {bubbles: true}));
            input.dispatchEvent(new Event('change', {bubbles: true}));
            return;
        }
        // a tap outside closes the sheet; a dialog opened from inside it ("Yangi haridor", confirm) does not
        const open = document.querySelector('.is-open[data-sheet]');
        if (open && (event.target.closest('[data-sheet-close]') || !open.contains(event.target) && !event.target.closest('dialog'))) {
            toggleSheet(open, false);
        }
    });
    document.addEventListener('keydown', function (event) {
        // Esc in a dialog opened from the sheet ("Yangi haridor") closes only the dialog
        if (event.key === 'Escape' && !document.querySelector('dialog[open]')) {
            toggleSheet(document.querySelector('.is-open[data-sheet]'), false);
        }
    });
    // phones: a field of an open sheet gets the middle of the screen, above the on-screen keyboard
    document.addEventListener('focusin', function (event) {
        const el = event.target;
        if (el.matches && el.matches('input:not([type=hidden]), select, textarea') && el.closest('.is-open[data-sheet]')) {
            setTimeout(() => el.scrollIntoView({block: 'center'}), 300);
        }
    });
    document.addEventListener('change', function (event) {
        if (event.target.matches('select[data-sort-select]') && event.target.value) window.location.href = event.target.value;
    });

    // a field inside a closed phone sheet (the side panel of a document form) cannot take the cursor: open the sheet;
    // a field outside an open sheet (a product line) would stay under it: close the sheet
    function revealField(el) {
        if (!el) return;
        const open = document.querySelector('.is-open[data-sheet]');
        if (open && !open.contains(el)) toggleSheet(open, false);
        const sheet = el.closest('[data-sheet]');
        if (sheet && !sheet.classList.contains('is-open') && !el.offsetParent) toggleSheet(sheet, true);
        if (el.offsetParent) el.scrollIntoView({block: 'center'});
    }

    function countFilters() {
        document.querySelectorAll('[data-filter-count]').forEach(badge => {
            const box = document.getElementById(badge.dataset.filterCount);
            const filled = box ? Array.from(box.querySelectorAll('select, input')).filter(el =>
                !/^(hidden|search|submit|button)$/.test(el.type) && (el.type === 'checkbox' ? el.checked : el.value)).length : 0;
            badge.textContent = filled;
            badge.classList.toggle('hidden', !filled);
        });
    }

    function fillTopbarTitle() {
        const name = document.title.replace(/\s*\|\s*Ekopen (?:CRM|ERP)\s*$/, '');
        document.querySelectorAll('[data-topbar-title]').forEach(el => { el.textContent = name; });
    }

    /* ---------------- recently used pages ---------------- */
    const RECENT_KEY = document.documentElement.dataset.preferencePrefix + 'recent'
        + (document.documentElement.hasAttribute('data-erp-demo') ? '.' + document.documentElement.lang : '');

    function rememberPage() {
        const path = window.location.pathname;
        if (path === '/' || path.startsWith('/login') || document.body.dataset.noRecent !== undefined) return;
        const title = (document.title || '').split('|')[0].trim() || path;
        const list = store.get(RECENT_KEY, []).filter(item => item.href !== path);
        list.unshift({href: path, title: title});
        store.set(RECENT_KEY, list.slice(0, 6));
    }

    /* ---------------- command palette (Ctrl+K) ---------------- */
    const palette = {
        dialog: null, input: null, list: null, items: [], active: 0, timer: null, seq: 0,

        init() {
            this.dialog = document.getElementById('cmd-palette');
            if (!this.dialog) return;
            this.input = this.dialog.querySelector('[data-cmd-input]');
            this.list = this.dialog.querySelector('[data-cmd-list]');
            this.static = Array.from(this.dialog.querySelector('template[data-cmd-source]').content.querySelectorAll('a')).map(a => ({
                href: a.getAttribute('href'),
                title: a.textContent.trim(),
                icon: a.dataset.icon || 'bi-arrow-right-short',
                meta: a.dataset.meta || '',
                keywords: (a.textContent + ' ' + (a.dataset.keywords || '')).toLowerCase(),
            }));
            this.input.addEventListener('input', () => this.render());
            this.input.addEventListener('keydown', e => this.onKey(e));
            this.list.addEventListener('mousemove', e => {
                const el = e.target.closest('[data-idx]');
                if (el) this.select(Number(el.dataset.idx));
            });
        },

        open() {
            if (!this.dialog) return;
            this.input.value = '';
            this.render();
            this.dialog.showModal();
            this.input.focus();
        },

        render() {
            const q = this.input.value.trim().toLowerCase();
            let items;
            if (!q) {
                const recent = store.get(RECENT_KEY, [])
                    .filter(r => r.href !== window.location.pathname)
                    .slice(0, 4)
                    .map(r => ({href: r.href, title: r.title, icon: 'bi-clock-history', meta: "So'nggi", group: "So'nggi ochilganlar"}));
                items = recent.concat(this.static.map(s => Object.assign({group: gettext("Bo'limlar va amallar")}, s)));
            } else {
                const words = q.split(/\s+/);
                items = this.static
                    .filter(s => words.every(w => s.keywords.includes(w)))
                    .map(s => Object.assign({group: gettext("Bo'limlar va amallar")}, s));
                this.searchCustomers(q);
            }
            this.items = items;
            this.draw();
        },

        draw() {
            let html = '';
            let group = null;
            this.items.forEach((item, idx) => {
                if (item.group !== group) {
                    group = item.group;
                    html += `<li class="px-3 pt-3 pb-1 text-[0.7rem] font-semibold uppercase tracking-wider text-base-content/45">${escapeHtml(group)}</li>`;
                }
                html += `<li><a class="cmd-item" role="option" data-idx="${idx}" href="${escapeHtml(item.href)}">
                    <i class="bi ${escapeHtml(item.icon)} text-base-content/60"></i><span>${escapeHtml(item.title)}</span>
                    <span class="cmd-meta">${escapeHtml(item.meta || '')}</span></a></li>`;
            });
            if (!this.items.length) {
                html = `<li class="empty-state"><i class="bi bi-search"></i>${gettext("Hech narsa topilmadi")}</li>`;
            }
            this.list.innerHTML = html;
            this.select(0);
        },

        searchCustomers(q) {
            clearTimeout(this.timer);
            if (q.length < 2) return;
            const seq = ++this.seq;
            this.timer = setTimeout(() => {
                searchCustomers(q, 6)
                    .then(rows => {
                        if (seq !== this.seq || !this.dialog.open) return;
                        const customers = rows.slice(0, 6).map(c => ({
                            href: `/customers/${c.id}`,
                            title: c.name,
                            icon: 'bi-person',
                            meta: `${gettext("Qarz")}: ${fmt(c.debt)}`,
                            group: gettext("Haridorlar"),
                        }));
                        this.items = this.items.filter(i => i.group !== gettext("Haridorlar")).concat(customers);
                        const keep = this.active;
                        this.draw();
                        this.select(Math.min(keep, this.items.length - 1));
                    })
                    .catch(() => { /* server unreachable: static items still work */ });
            }, 200);
        },

        select(idx) {
            const options = this.list.querySelectorAll('[data-idx]');
            if (!options.length) return;
            this.active = Math.max(0, Math.min(idx, options.length - 1));
            options.forEach(o => o.setAttribute('aria-selected', 'false'));
            const current = options[this.active];
            current.setAttribute('aria-selected', 'true');
            current.scrollIntoView({block: 'nearest'});
        },

        onKey(e) {
            if (e.key === 'ArrowDown') {
                e.preventDefault();
                this.select(this.active + 1);
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                this.select(this.active - 1);
            } else if (e.key === 'Enter') {
                const current = this.list.querySelector('[aria-selected="true"]');
                if (current) {
                    e.preventDefault();
                    window.location.href = current.getAttribute('href');
                }
            }
        },
    };

    document.addEventListener('click', function (event) {
        if (event.target.closest('[data-cmd-open]')) {
            event.preventDefault();
            palette.open();
        }
    });

    /* ---------------- keyboard shortcuts ---------------- */
    const SHORTCUTS = {
        F2: '/document/sales/create',
        F4: '/document/purchase/create',
        F8: '/payments/customer/create',
    };

    function typingInField(target) {
        return target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
    }

    document.addEventListener('keydown', function (event) {
        if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 'k') {
            event.preventDefault();
            palette.open();
            return;
        }
        if (SHORTCUTS[event.key] && !event.ctrlKey && !event.altKey && !event.metaKey) {
            event.preventDefault();
            if (window.location.pathname !== SHORTCUTS[event.key]) window.location.href = SHORTCUTS[event.key];
            return;
        }
        if (event.key === '/' && !typingInField(event.target) && !event.ctrlKey && !event.metaKey) {
            const search = document.querySelector('[data-search]');
            if (search) {
                event.preventDefault();
                search.focus();
                search.select && search.select();
            }
        }
    });

    /* ---------------- combobox (type-ahead select) ----------------
     * Ekopen.combo(input, {load, onPick, minChars, empty, action})
     *   load(query) -> Promise<[{id, label, meta, disabled, hint}]>  (local filter or server search)
     *   onPick(item) called on click / Enter; Escape closes; ArrowUp/Down move.
     *   action: {label(query), onPick(query)} adds one last row (e.g. "+ Yangi haridor") under the results.
     * The list <ul class="combo-list"> is created next to the input (inside a .combo wrapper).
     */
    function combo(input, options) {
        const opts = Object.assign({minChars: 0, delay: 0, empty: gettext("Hech narsa topilmadi")}, options);
        const wrap = input.closest('.combo') || input.parentElement;
        let list = wrap.querySelector('.combo-list');
        if (!list) {
            list = document.createElement('ul');
            list.className = 'combo-list hidden';
            list.setAttribute('role', 'listbox');
            wrap.appendChild(list);
        }
        input.setAttribute('role', 'combobox');
        input.setAttribute('aria-autocomplete', 'list');
        input.setAttribute('aria-expanded', 'false');
        input.setAttribute('autocomplete', 'off');

        let items = [];
        let active = -1;
        let seq = 0;
        let timer = null;

        function close() {
            list.classList.add('hidden');
            input.setAttribute('aria-expanded', 'false');
            active = -1;
        }

        function highlight(idx) {
            const nodes = list.querySelectorAll('[data-idx]');
            if (!nodes.length) return;
            active = Math.max(0, Math.min(idx, nodes.length - 1));
            nodes.forEach(n => n.setAttribute('aria-selected', 'false'));
            nodes[active].setAttribute('aria-selected', 'true');
            nodes[active].scrollIntoView({block: 'nearest'});
        }

        function draw(message) {
            if (message) {
                list.innerHTML = `<li class="px-3 py-2 text-sm text-base-content/60">${message}</li>`;
            } else if (!items.length) {
                list.innerHTML = `<li class="px-3 py-2 text-sm text-base-content/60">${escapeHtml(opts.empty)}</li>`;
            } else {
                const found = items.some(item => !item.action);
                list.innerHTML = (found ? '' : `<li class="px-3 py-2 text-sm text-base-content/60">${escapeHtml(opts.empty)}</li>`)
                    + items.map((item, idx) => `<li><button type="button" tabindex="-1" class="combo-option${item.action ? ' border-t border-base-300 text-primary' : ''}"
                    data-idx="${idx}" aria-disabled="${item.disabled ? 'true' : 'false'}">
                    <span class="min-w-0 flex-1 truncate">${item.action ? '<i class="bi bi-person-plus"></i> ' : ''}${escapeHtml(item.label)}</span>
                    ${item.meta ? `<span class="cmd-meta whitespace-nowrap">${escapeHtml(item.meta)}</span>` : ''}
                    </button></li>`).join('');
            }
            list.classList.remove('hidden');
            input.setAttribute('aria-expanded', 'true');
            if (items.length) highlight(items.findIndex(i => !i.disabled) >= 0 ? items.findIndex(i => !i.disabled) : 0);
        }

        function refresh() {
            const q = input.value.trim();
            if (q.length < opts.minChars) {
                close();
                return;
            }
            const mine = ++seq;
            clearTimeout(timer);
            timer = setTimeout(() => {
                if (!list.innerHTML) draw('<span class="loading loading-dots loading-xs"></span> Yuklanmoqda…');
                Promise.resolve(opts.load(q)).then(result => {
                    if (mine !== seq || document.activeElement !== input) return;
                    items = (result || []).concat(actionItems(q));
                    draw();
                }).catch(() => {
                    if (mine !== seq) return;
                    items = actionItems(q);
                    if (items.length) draw(); else draw(gettext("Ro'yxatni yuklab bo'lmadi. Server bilan aloqani tekshiring."));
                });
            }, opts.delay);
        }

        function actionItems(q) {
            return opts.action ? [{action: true, label: opts.action.label(q), query: q}] : [];
        }

        function pick(idx) {
            const item = items[idx];
            if (!item || item.disabled && !opts.pickDisabled) return false;
            close();
            if (item.action) opts.action.onPick(item.query);
            else opts.onPick(item);
            return true;
        }

        input.addEventListener('input', refresh);
        input.addEventListener('focus', () => { if (opts.openOnFocus) refresh(); });
        input.addEventListener('keydown', function (e) {
            const open = !list.classList.contains('hidden') && items.length;
            if (e.key === 'ArrowDown') {
                e.preventDefault();
                if (!open) refresh(); else highlight(active + 1);
            } else if (e.key === 'ArrowUp' && open) {
                e.preventDefault();
                highlight(active - 1);
            } else if (e.key === 'Enter' && open && active >= 0) {
                e.preventDefault();
                e.stopPropagation();
                pick(active);
            } else if (e.key === 'Escape' && !list.classList.contains('hidden')) {
                e.preventDefault();
                e.stopPropagation();
                close();
            }
        });
        input.addEventListener('blur', () => setTimeout(close, 150));
        list.addEventListener('mousedown', e => e.preventDefault());
        list.addEventListener('click', function (e) {
            const node = e.target.closest('[data-idx]');
            if (node) pick(Number(node.dataset.idx));
        });
        return {refresh: refresh, close: close, isOpen: () => !list.classList.contains('hidden')};
    }

    /* ---------------- customer search ----------------
     * /api/customer/list/?search= matches every typed word against first name, last name and phone
     * ("Valiyev Ali", "90 123 45 67"), debtors first, at most `limit` rows. Callers debounce (250 ms).
     */
    function searchCustomers(query, limit) {
        const q = (query || '').trim();
        if (!q) return Promise.resolve([]);
        const params = new URLSearchParams({search: q, limit: String(limit || 30)});
        return getJSON(`/api/customer/list/?${params}`)
            .then(data => (Array.isArray(data) ? data : data.results || []).map(c => ({
                id: String(c.id),
                name: c.get_full_name || c.name || '',
                phone: c.phone_number || '',
                debt: Number(c.get_total_debt) || 0,
            })));
    }

    /* ---------------- JSON API: POST and errors ----------------
     * Every API error has one shape: {"detail": "<one Uzbek sentence>", "fields": {"<name>": ["<message>"]}}.
     */
    function csrfToken() {
        const input = document.querySelector('input[name=csrfmiddlewaretoken]');
        const cookieName = document.documentElement.hasAttribute('data-erp-demo') ? 'ekopen_demo_csrf' : 'csrftoken';
        return getCookie(cookieName) || (input ? input.value : '');
    }

    function getJSON(url) {
        return fetch(url, {credentials: 'same-origin', headers: {'Accept': 'application/json'}}).then(r => {
            if (r.ok) return r.json();
            return r.json().catch(() => null).then(data => {
                const error = new Error(String(r.status));
                error.status = r.status;
                error.data = data;
                throw error;
            });
        });
    }

    function postJSON(url, body) {
        return fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrfToken(), 'Accept': 'application/json'},
            body: JSON.stringify(body || {}),
        }).then(r => r.json().catch(() => ({})).then(data => ({ok: r.ok, status: r.status, data: data})));
    }

    function clearErrors(scope) {
        if (!scope) return;
        scope.querySelectorAll('[data-api-error]').forEach(el => el.remove());
        scope.querySelectorAll('.input-error, .select-error').forEach(el => el.classList.remove('input-error', 'select-error'));
    }

    // returns true when at least one message found its field
    function showErrors(scope, data, fallback) {
        const payload = data || {};
        const detail = payload.detail || fallback || "So'rov bajarilmadi. Qaytadan urinib ko'ring.";
        let placed = false;
        let first = null;
        clearErrors(scope);
        Object.entries(payload.fields || {}).forEach(([name, messages]) => {
            const field = scope && scope.querySelector(`[name="${CSS.escape(name)}"]`);
            if (!field) return;
            field.classList.add(field.tagName === 'SELECT' ? 'select-error' : 'input-error');
            const box = field.closest('[data-error-box]') || field.closest('.field') || field.parentElement;
            [].concat(messages).forEach(message => {
                box.insertAdjacentHTML('beforeend', `<p class="field-error" data-api-error>${escapeHtml(message)}</p>`);
            });
            placed = true;
            first = first || field;
        });
        toast(detail, 'error');
        if (first) first.focus();
        return placed;
    }

    /* ---------------- "Yangi haridor" dialog (widgets/customer_quick_create.html) ---------------- */
    function quickCustomer(prefill) {
        const dialog = document.getElementById('quick-customer-dialog');
        if (!dialog) return Promise.resolve(null);
        const form = dialog.querySelector('form#quick-customer-form');
        form.reset();
        clearErrors(form);
        // what was typed in the search goes to the phone field when it looks like a number, else to the names
        const text = (prefill || '').trim();
        if (text) {
            if (/^[\d\s+()-]+$/.test(text)) {
                form.elements.phone_number.value = text;
            } else {
                const words = text.split(/\s+/);
                form.elements.first_name.value = words.shift();
                form.elements.last_name.value = words.join(' ');
            }
        }
        return new Promise(resolve => {
            let result = null;
            const submitButton = form.querySelector('[type=submit]');

            function onSubmit(e) {
                e.preventDefault();
                if (submitButton.disabled) return;
                if (!form.elements.first_name.value.trim()) {
                    showErrors(form, {detail: gettext("Ismni kiriting."), fields: {first_name: [gettext("Ismni kiriting.")]}});
                    return;
                }
                submitButton.disabled = true;
                submitButton.insertAdjacentHTML('afterbegin', '<span class="loading loading-spinner loading-xs"></span>');
                postJSON('/api/customer/create/', {
                    first_name: form.elements.first_name.value,
                    last_name: form.elements.last_name.value,
                    phone_number: form.elements.phone_number.value,
                }).then(res => {
                    if (!res.ok) {
                        showErrors(form, res.data);
                        return;
                    }
                    const c = res.data;
                    result = {id: String(c.id), name: c.name, phone: c.phone_number || '', debt: Number(c.debt) || 0,
                              existing: !!c.existing};
                    dialog.close();
                }).catch(() => {
                    showErrors(form, {detail: gettext("Server bilan aloqa yo'q. Qaytadan urinib ko'ring.")});
                }).finally(() => {
                    submitButton.disabled = false;
                    submitButton.querySelectorAll('.loading').forEach(s => s.remove());
                });
            }

            function onCancel(e) {
                if (e.target.closest('[data-quick-customer-cancel]')) dialog.close();
            }

            function onClose() {
                form.removeEventListener('submit', onSubmit);
                dialog.removeEventListener('click', onCancel);
                dialog.removeEventListener('close', onClose);
                resolve(result);
            }

            form.addEventListener('submit', onSubmit);
            dialog.addEventListener('click', onCancel);
            dialog.addEventListener('close', onClose);
            dialog.showModal();
            const first = Array.from(form.querySelectorAll('input')).find(i => !i.value) || form.elements.first_name;
            first.focus();
        });
    }

    /* ---------------- theme ----------------
     * templates/base.html sets data-theme before the CSS paints (server value CustomUser.theme, cached in
     * localStorage "ekopen.theme", "system" follows prefers-color-scheme). Here: the toggle, saving, and the
     * "ekopen:theme" event pages listen to (charts redraw with the new colours).
     */
    const THEME_NAMES = {light: 'ekopen', dark: 'ekopen-dark'};
    const darkQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

    function themePreference() {
        const root = document.documentElement;
        return root.dataset.themePref || store.getRaw(root.dataset.preferencePrefix + 'theme') || 'system';
    }

    function effectiveTheme(pref) {
        if (pref === 'light' || pref === 'dark') return pref;
        return darkQuery && darkQuery.matches ? 'dark' : 'light';
    }

    function paintTheme(pref) {
        const root = document.documentElement;
        const mode = effectiveTheme(pref);
        const name = THEME_NAMES[mode];
        document.querySelectorAll('[data-theme-toggle]').forEach(button => {
            const label = mode === 'dark' ? gettext("Yorug' temaga o'tish") : gettext("Qorong'i temaga o'tish");
            button.setAttribute('title', label);
            button.setAttribute('aria-label', label);
            button.setAttribute('aria-pressed', mode === 'dark' ? 'true' : 'false');
        });
        if (root.dataset.theme === name) return;
        root.dataset.theme = name;
        document.dispatchEvent(new CustomEvent('ekopen:theme', {detail: {theme: mode}}));
    }

    function setTheme(pref) {
        const root = document.documentElement;
        store.setRaw(root.dataset.preferencePrefix + 'theme', pref);
        paintTheme(pref);
        if (root.dataset.themePref === undefined) return;  // login page: only this browser remembers it
        root.dataset.themePref = pref;
        postJSON('/api/settings/theme/', {theme: pref}).then(res => {
            if (!res.ok) showErrors(null, res.data, gettext("Temani saqlab bo'lmadi, faqat shu brauzerda eslab qolindi."));
        }).catch(() => toast(gettext("Temani saqlab bo'lmadi, faqat shu brauzerda eslab qolindi."), 'warning'));
    }

    document.addEventListener('click', function (event) {
        if (!event.target.closest('[data-theme-toggle]')) return;
        event.preventDefault();
        setTheme(effectiveTheme(themePreference()) === 'dark' ? 'light' : 'dark');
    });
    if (darkQuery && darkQuery.addEventListener) {
        darkQuery.addEventListener('change', () => { if (themePreference() === 'system') paintTheme('system'); });
    }

    /* ---------------- chart colours ---------------- */
    // any CSS colour (oklch, color-mix, var) -> "rgb(...)"/"rgba(...)" that Chart.js understands
    const probe = document.createElement('canvas');
    probe.width = probe.height = 1;
    function toRgb(color) {
        const ctx = probe.getContext('2d', {willReadFrequently: true});
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = 'rgba(0, 0, 0, 0)';
        ctx.fillStyle = color;
        ctx.fillRect(0, 0, 1, 1);
        const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
        return a === 255 ? `rgb(${r}, ${g}, ${b})` : `rgba(${r}, ${g}, ${b}, ${(a / 255).toFixed(3)})`;
    }

    function cssColor(variable) {
        const el = document.createElement('span');
        el.style.color = `var(${variable})`;
        el.style.display = 'none';
        document.body.appendChild(el);
        const value = getComputedStyle(el).color;
        el.remove();
        return toRgb(value);
    }

    function alpha(color, a) {
        const m = String(color).match(/rgba?\(([^)]+)\)/);
        if (!m) return color;
        const [r, g, b] = m[1].split(',').map(x => x.trim());
        return `rgba(${r}, ${g}, ${b}, ${a})`;
    }

    function chartTheme(Chart) {
        const t = {
            text: cssColor('--chart-text'),
            grid: cssColor('--chart-grid'),
            sales: cssColor('--chart-sales'),
            payments: cssColor('--chart-payments'),
            cost: cssColor('--chart-cost'),
            surface: cssColor('--color-base-100'),
            content: cssColor('--color-base-content'),
            border: cssColor('--color-base-300'),
        };
        if (Chart && Chart.defaults) {
            Chart.defaults.color = t.text;
            Chart.defaults.borderColor = t.grid;
            const tip = Chart.defaults.plugins.tooltip;
            tip.backgroundColor = t.surface;
            tip.titleColor = t.content;
            tip.bodyColor = t.content;
            tip.borderColor = t.border;
            tip.borderWidth = 1;
        }
        return t;
    }

    /* ---------------- start ---------------- */
    function start() {
        paintTheme(themePreference());
        setRail(document.documentElement.dataset.rail === '1');
        titleSidebarLinks();
        fillTopbarTitle();
        countFilters();
        const operations = document.querySelector('[data-topbar-operations]');
        if (operations) {
            document.addEventListener('click', event => {
                if (operations.open && !operations.contains(event.target)) operations.open = false;
            });
            operations.addEventListener('keydown', event => {
                if (event.key === 'Escape' && operations.open) {
                    operations.open = false;
                    operations.querySelector('summary').focus();
                }
            });
        }
        // long sections (details[data-phone-closed]) start closed on phones, open on md+
        if (window.matchMedia('(width < 48rem)').matches) {
            document.querySelectorAll('details[data-phone-closed]').forEach(d => { d.open = false; });
        }
        // a server-side error inside a phone sheet (the first error of the form is there): show it open, the page
        // script then puts the cursor into the first marked field
        document.querySelectorAll('.doc-sheet[data-sheet]').forEach(sheet => {
            const first = (sheet.closest('form') || sheet).querySelector('.input-error, .select-error, .field-error:not(.hidden)');
            if (first && sheet.contains(first)) revealField(first);
        });
        refreshNetStatus();
        palette.init();
        rememberPage();
        // Django messages rendered by widgets/messages.html disappear on their own (errors stay longer)
        document.querySelectorAll('#toast-root [data-autodismiss]').forEach(el => {
            setTimeout(() => el.remove(), Number(el.dataset.autodismiss));
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', start);
    } else {
        start();
    }

    window.Ekopen = {
        toast: toast, confirm: confirmDialog, fmt: fmt, parse: parse, getCookie: getCookie,
        escape: escapeHtml, store: store, combo: combo, searchCustomers: searchCustomers,
        setTheme: setTheme, chartTheme: chartTheme, alpha: alpha, formatMessage: formatMessage,
        getJSON: getJSON, postJSON: postJSON, showErrors: showErrors, clearErrors: clearErrors, quickCustomer: quickCustomer,
        revealField: revealField, submitter: submitter, submit: submit,
    };
})();
