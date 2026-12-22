// Runs inside the page, always called as fn([action, args, el]).
// It also walks open Shadow DOM, where some job boards mount parts of their forms.
([action, args, el]) => {
  const STANDARD = 'input, textarea, select, button, summary, a[href], [contenteditable=""], [contenteditable=true], ' +
    '[role=button], [role=link], [role=menuitem], [role=menuitemradio], [role=menuitemcheckbox], [role=option], ' +
    '[role=tab], [role=radio], [role=checkbox], [role=switch], [role=combobox], [role=textbox], [onclick], ' +
    '[tabindex]:not([tabindex="-1"])';
  const POPUP = '[role=listbox], [class*=dropdown], [class*=autocomplete], [class*=suggest], [class*=typeahead], ' +
    '[class*=picker], [class*=calendar], [class*=select2], [class*=menu]';
  const BUTTON_ROLES = /^(button|link|menuitem|menuitemradio|menuitemcheckbox|option|tab|radio|checkbox|switch)$/;

  const clean = (t, n = 120) => {
    t = String(t || '').replace(/\s+/g, ' ').trim();
    const m = (t.length - 1) / 2;   // some sites repeat the text for screen readers
    if (Number.isInteger(m) && m > 2 && t[m] === ' ' && t.slice(0, m) === t.slice(m + 1)) t = t.slice(0, m);
    return t.slice(0, n);
  };
  const fold = (t, n = 400) => clean(t, n).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const attr = (e, a) => (e.getAttribute && e.getAttribute(a)) || '';
  const roleOf = e => attr(e, 'role').toLowerCase();
  const typeOf = e => (e.tagName === 'INPUT' ? (e.type || 'text') : e.tagName).toLowerCase();
  const checkable = e => e.tagName === 'INPUT' && (e.type === 'radio' || e.type === 'checkbox');
  const visible = e => {
    const r = e.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) return false;
    const s = getComputedStyle(e);
    return s.visibility !== 'hidden' && s.display !== 'none';
  };
  const parentOf = e => e.parentElement || (e.getRootNode && e.getRootNode().host) || null;
  const closest = (e, sel) => { for (let x = e; x; x = parentOf(x)) if (x.matches && x.matches(sel)) return x; return null; };
  const holds = (a, b) => { for (let x = b; x; x = parentOf(x)) if (x === a) return true; return false; };
  const byId = (e, id) => {
    const r = e.getRootNode();
    return (r.getElementById && r.getElementById(id)) || document.getElementById(id);
  };
  const everything = root => {
    const out = [];
    const walk = node => {
      for (const e of node.querySelectorAll('*')) { out.push(e); if (e.shadowRoot) walk(e.shadowRoot); }
    };
    walk(root);
    return out;
  };
  const textOf = e => (e && (e.innerText !== undefined ? e.innerText : e.textContent)) || '';
  const refTexts = (e, a) => attr(e, a).split(/\s+/).filter(Boolean).map(i => textOf(byId(e, i))).join(' ');
  const ariaName = e => refTexts(e, 'aria-labelledby');

  // Text of a radio or checkbox option. Some sites leave the label empty and put "Yes" in a sibling.
  const optionText = e => {
    const t = clean((e.labels ? [...e.labels] : []).map(textOf).join(' '));
    if (t) return t;
    for (let x = parentOf(e), i = 0; x && i < 7; x = parentOf(x), i++) {
      if (x.querySelectorAll('input[type=radio], input[type=checkbox], [role=radio], [role=checkbox]').length > 1) break;
      if (x.matches('form, dialog, body, fieldset, [role=dialog], [role=radiogroup]')) break;
      const s = clean(textOf(x));
      if (s) return s;
    }
    return clean(attr(e, 'aria-label') || ariaName(e) || (e.value !== 'on' ? e.value : '') || e.name);
  };
  const groupOf = e => closest(e, 'fieldset, [role=radiogroup], [role=group]');
  const siblings = e => {
    if (e.tagName === 'INPUT' && e.name) {
      const root = e.form || e.getRootNode();
      return [...root.querySelectorAll('input[type=radio], input[type=checkbox]')]
        .filter(x => x.name === e.name && x.type === e.type);
    }
    const g = groupOf(e);
    return g ? [...g.querySelectorAll('input[type=radio], input[type=checkbox], [role=radio], [role=checkbox]')] : [e];
  };
  const questionOf = e => {
    const option = optionText(e);
    const aria = clean(attr(e, 'aria-label'), 200);
    if (aria && aria !== option) return aria;
    const g = groupOf(e);
    if (g) {
      const legend = g.querySelector('legend');
      const t = clean((legend && textOf(legend)) || ariaName(g) || attr(g, 'aria-label'), 200);
      if (t) return t;
    }
    const list = siblings(e);
    if (list.length < 2) return '';
    let x = parentOf(e);
    while (x && !list.every(h => holds(x, h))) x = parentOf(x);
    for (let i = 0; x && i < 4 && !x.matches('body, form'); x = parentOf(x), i++) {
      let t = clean(textOf(x), 400);
      for (const h of list) { const o = optionText(h); if (o && t.endsWith(o)) t = t.slice(0, -o.length).trim(); }
      for (const h of list) t = t.replace(optionText(h), '').trim();
      if (t.length > 2) return t.slice(0, 200);
    }
    return '';
  };

  const iconOf = e => {
    for (const h of e.querySelectorAll('[aria-label], [title], img[alt], svg title')) {
      const t = clean(attr(h, 'aria-label') || attr(h, 'title') || attr(h, 'alt') || h.textContent);
      if (t) return t;
    }
    for (const h of [e, ...e.querySelectorAll('i, svg, span, use')]) {
      const c = (attr(h, 'class') + ' ' + attr(h, 'href')).match(/(?:icon|fa|ico|glyphicon)[_a-z0-9]*[-_#][-_a-z0-9]+/i);
      if (c) return '(' + c[0] + ')';
    }
    return '';
  };
  const labelOf = e => {
    if (checkable(e) || roleOf(e) === 'radio' || roleOf(e) === 'checkbox') return optionText(e);
    const field = /^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName) || e.isContentEditable || roleOf(e) === 'textbox';
    if (field && !/^(button|submit|reset|image)$/.test(typeOf(e))) {
      const wrap = closest(e, 'label');
      return clean((e.labels && [...e.labels].map(textOf).join(' ').trim()) || ariaName(e) || attr(e, 'aria-label') ||
        (wrap && textOf(wrap)) || e.placeholder || attr(e, 'title') || e.name || e.id);
    }
    let t = clean(textOf(e) || (e.tagName === 'INPUT' ? e.value : ''), 160);
    if (!t) t = clean(attr(e, 'aria-label') || ariaName(e) || attr(e, 'title')) || iconOf(e);
    if (!t && roleOf(e) === 'switch') t = optionText(e);
    if (!t && attr(e, 'href')) t = '(link ' + attr(e, 'href').split('?')[0].slice(-50) + ')';
    return t;
  };

  const assignRefs = list => {   // refs are never recycled: an element keeps its own while it exists
    const root = document.documentElement;
    let n = parseInt(attr(root, 'data-bc-n') || '0', 10);
    const used = new Set();
    for (const e of list) {
      const r = attr(e, 'data-bc-ref');
      if (!r || used.has(r)) e.setAttribute('data-bc-ref', 'f' + (++n));
      used.add(attr(e, 'data-bc-ref'));
    }
    root.setAttribute('data-bc-n', String(n));
  };

  const dialogs = list => list.filter(e => (e.tagName === 'DIALOG' ? e.open : (roleOf(e) === 'dialog' ||
    roleOf(e) === 'alertdialog' || attr(e, 'aria-modal') === 'true')) && visible(e));
  const isModal = d => { try { return d.matches(':modal'); } catch (_) { return false; } };
  const topModal = list => dialogs(list).filter(isModal).pop();

  const usable = e => {
    // a 0x0 pixel radio still works when its label or its option text is visible
    if (visible(e)) return true;
    if (!checkable(e)) return false;
    if (e.labels && [...e.labels].some(visible)) return true;
    const p = parentOf(e);
    return !!(p && visible(p) && optionText(e));
  };

  const candidates = list => {
    const base = new Set();
    for (const e of list) {
      if (!e.matches(STANDARD) || (e.tagName === 'INPUT' && e.type === 'hidden')) continue;
      if (e.tagName === 'INPUT' && e.type === 'file') { base.add(e); continue; }
      if (!usable(e)) continue;
      if (e.matches('dialog, [role=dialog], [role=listbox], fieldset') && !e.matches('button, a')) continue;
      base.add(e);
    }
    // elements whose click comes from addEventListener: the hand cursor gives them away
    for (const e of list) {
      if (base.has(e) || /^(LABEL|HTML|BODY|OPTION|SVG|PATH|IMG|I)$/i.test(e.tagName) || !visible(e)) continue;
      const inPopup = /^(LI|TD)$/.test(e.tagName) && closest(e, POPUP);
      const p = parentOf(e);
      const hand = getComputedStyle(e).cursor === 'pointer' && !(p && getComputedStyle(p).cursor === 'pointer');
      if (!inPopup && !hand) continue;
      let inside = false;
      for (let x = p; x && !inside; x = parentOf(x)) inside = base.has(x) && !x.matches('[tabindex]:not(button):not(a)');
      if (inside || [...base].some(b => e.contains(b))) continue;
      if (!clean(textOf(e)) && !iconOf(e)) continue;
      e.__bcHand = true;
      base.add(e);
    }
    return list.filter(e => base.has(e));
  };

  const placeOf = e => {
    const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    const v = y < innerHeight / 3 ? 'top' : y < 2 * innerHeight / 3 ? 'middle' : 'bottom';
    const h = x < innerWidth / 3 ? 'left' : x < 2 * innerWidth / 3 ? 'center' : 'right';
    return `${v} ${h} (${Math.round(x)},${Math.round(y)})`;
  };
  const errorOf = e => attr(e, 'aria-invalid') === 'true' ? clean(refTexts(e, 'aria-describedby')) || 'invalid' : '';
  const jobIdOf = e => {
    for (let x = e, i = 0; x && i < 5; x = parentOf(x), i++) {
      const v = attr(x, 'data-job-id') || attr(x, 'data-occludable-job-id') || attr(x, 'data-jk');
      if (v && v !== 'search') return v;
    }
    const m = /(?:jobs\/view\/|currentJobId=|[?&]jk=)([\w-]+)/.exec(attr(e, 'href'));
    return m ? m[1] : '';
  };
  const secret = e => e.type === 'password' || /^(cc-|one-time-code)/.test(attr(e, 'autocomplete'));

  const card = e => {
    const r = roleOf(e), t = typeOf(e);
    const f = { ref: attr(e, 'data-bc-ref'), type: t, label: labelOf(e) };
    if (checkable(e) || r === 'radio' || r === 'checkbox' || (r === 'switch' && !textOf(e))) {
      f.type = r || t;
      f.checked = checkable(e) ? e.checked : attr(e, 'aria-checked') === 'true';
      const q = questionOf(e);
      if (q && q !== f.label) f.question = q;
    } else if (e.tagName === 'SELECT') {
      f.options = [...e.options].map(o => clean(o.text, 80)).slice(0, 60);
      f.value = e.options[e.selectedIndex] ? clean(e.options[e.selectedIndex].text) : '';
    } else if (t === 'file') {
      if (e.accept) f.accept = e.accept.slice(0, 80);
      if (!visible(e)) f.hidden = true;
      if (e.files && e.files.length) f.value = [...e.files].map(x => x.name).join(', ');
    } else if (/^(button|submit|reset|image|summary)$/.test(t) || BUTTON_ROLES.test(r) || e.__bcHand) {
      f.type = 'button';
      if (r && r !== 'button') f.role = r;
      const st = attr(e, 'aria-selected') || attr(e, 'aria-checked') || attr(e, 'aria-pressed') || attr(e, 'data-state');
      if (st) f.state = st;
    } else if (t === 'a') {
      f.type = 'link';
    } else if (/^(input|textarea)$/i.test(e.tagName) || e.isContentEditable || r === 'textbox' || r === 'combobox') {
      if (!e.matches('input, textarea') && !e.isContentEditable) f.type = 'button';
      if (r === 'combobox' || attr(e, 'aria-autocomplete') || attr(e, 'list')) f.role = 'combobox';
      if (secret(e)) f.note = 'the user types this';
      else {
        f.value = clean(e.value !== undefined ? e.value : e.innerText, 200);
        if ((e.tagName === 'TEXTAREA' || e.isContentEditable) && f.value && !e.hasAttribute('data-bc-filled')) f.prefilled = true;
      }
      if (e.readOnly) f.readonly = true;
    } else f.type = 'button';
    const open = attr(e, 'aria-expanded');
    if (open) f.expanded = open === 'true';
    const href = attr(e, 'href');
    if (href && !/^(#|javascript:)/.test(href)) {
      f.href = (e.href || href).replace(/([?&])(trk|trackingId|refId|utm_\w+|eBP)=[^&]*/g, '$1').replace(/[?&]+$/, '').slice(0, 160);
    }
    const job = jobIdOf(e);
    if (job && /^(button|link)$/.test(f.type)) f.job_id = job;
    if (e.required || attr(e, 'aria-required') === 'true') f.required = true;
    if (e.disabled || attr(e, 'aria-disabled') === 'true') f.disabled = true;
    const err = errorOf(e);
    if (err) f.error = err;
    if (!f.label || f.label[0] === '(') f.place = placeOf(e);
    return f;
  };
  const fingerprint = f => [f.type, f.role || '', f.label, f.question || ''].join('|');

  const fileInputFor = from => {
    // file input that belongs to a button or label (it is almost always hidden)
    if (from.matches('input[type=file]')) return from;
    if (from.control && from.control.type === 'file') return from.control;
    const l = closest(from, 'label');
    if (l && l.control && l.control.type === 'file') return l.control;
    for (let x = from, i = 0; x && i < 6; x = parentOf(x), i++) {
      const c = [...x.querySelectorAll('input[type=file]')];
      if (c.length === 1) return c[0];
      if (c.length > 1 || x.matches('form, dialog, [role=dialog], body')) return null;
    }
    return null;
  };

  const actions = {
    list() {
      const all = everything(document), ds = dialogs(all), modal = topModal(all);
      let c = candidates(all), covered = 0;
      if (modal) { const before = c.length; c = c.filter(e => holds(modal, e)); covered = before - c.length; }
      if (args.on_screen) c = c.filter(e => {
        const r = e.getBoundingClientRect();
        return r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
      });
      assignRefs(c);
      const items = c.map(e => {
        const f = card(e);
        if (!modal && ds.some(d => holds(d, e))) f.dialog = true;
        f.fingerprint = fingerprint(f);
        return f;
      });
      const weight = f => f.dialog || f.role === 'option' ? 0 : 1;
      items.sort((a, b) => weight(a) - weight(b));
      const d = modal || ds[0];
      return { items, covered, dialog: d ? clean(attr(d, 'aria-label') || ariaName(d) || textOf(d.querySelector('h1, h2, h3')) || 'open', 80) : '' };
    },
    values() {
      const out = {};
      for (const e of everything(document)) {
        if (!e.matches('input, textarea, select') || secret(e) || /^(hidden|file|button|submit)$/.test(e.type)) continue;
        const k = (checkable(e) ? questionOf(e) + ' ' : '') + labelOf(e) + '|' + (e.name || e.id || '');
        const chosen = e.tagName === 'SELECT' && e.options[e.selectedIndex];
        out[k] = checkable(e) ? (e.checked ? 'checked' : 'unchecked') : clean(chosen ? chosen.text : e.value, 80);
      }
      return out;
    },
    errors() {
      const s = new Set();
      for (const e of everything(document)) {
        if (!visible(e)) continue;
        if (e.matches('[role=alert], [class*=error-message], [class*=feedback--error], [class*=invalid-feedback]')) {
          const t = clean(textOf(e), 160);
          if (t) s.add(t);
        } else if (errorOf(e)) s.add(labelOf(e) + ': ' + errorOf(e));
      }
      return [...s].slice(0, 5);
    },
    text() {   // innerText skips Shadow DOM, so it is added separately
      const all = everything(document), modal = topModal(all), parts = [];
      if (modal) parts.push('[OPEN DIALOG]\n' + textOf(modal) + '\n[END OF DIALOG]');
      parts.push(document.body ? document.body.innerText : '');
      for (const e of all) if (e.shadowRoot && visible(e))
        parts.push([...e.shadowRoot.children].filter(x => !/^(STYLE|SCRIPT)$/.test(x.tagName) && visible(x)).map(textOf).join('\n'));
      return parts.filter(x => x.trim()).join('\n');
    },
    prefilled() {   // letters or messages nobody reviewed, checked before a confirmed submit
      const pattern = /carta|cover|mensaje|message|presentaci|motivaci|introduc|nota|note/i;
      const all = everything(document), modal = topModal(all), out = [];
      for (const e of all) {
        if (!(e.tagName === 'TEXTAREA' || e.isContentEditable) || !visible(e) || e.hasAttribute('data-bc-filled')) continue;
        if (parentOf(e) && parentOf(e).isContentEditable) continue;
        if (modal && !holds(modal, e)) continue;
        const t = (e.value || e.innerText || '').trim(), label = labelOf(e);
        if (t.length >= 40 && (pattern.test(label) || t.length > 200)) out.push({ label: label.slice(0, 60), start: t.slice(0, 80) });
      }
      return out;
    },
    info() {
      const t = typeOf(el), body = (el.innerText || '').trim();
      return {
        card: card(el), usable: el.isConnected && (t === 'file' || usable(el)), tag: el.tagName, secret: secret(el),
        submit: attr(el, 'type').toLowerCase() === 'submit', readonly: !!el.readOnly, file: t === 'file',
        lines: body.split('\n').filter(x => x.trim()).length, length: body.length, checkable: checkable(el),
        editable: /^(INPUT|TEXTAREA)$/.test(el.tagName) && !/^(button|submit|reset|image|radio|checkbox|file)$/.test(t) || el.isContentEditable,
        filled: el.hasAttribute('data-bc-filled'), expanded: attr(el, 'aria-expanded') === 'true', in_form: !!closest(el, 'form'),
        previous: secret(el) ? '' : String(el.value !== undefined ? el.value : el.innerText || '').trim().slice(0, 80),
      };
    },
    target() {   // where the click really has to land
      if (!checkable(el) || visible(el) && getComputedStyle(el).opacity !== '0') return el;
      const l = [...(el.labels || [])].find(visible);
      return l || (visible(el) ? el : parentOf(el) || el);
    },
    watch() {
      el.__bcClicked = false;
      el.addEventListener('click', () => { el.__bcClicked = true; }, { capture: true, once: true });
      return true;
    },
    clicked: () => el.__bcClicked === true,
    group_option: () => siblings(el).find(x => fold(optionText(x)) === fold(args.text)) || null,
    group_texts: () => siblings(el).map(optionText),
    file_input: () => fileInputFor(el),
    only_file_input() {
      const all = everything(document), ds = dialogs(all);
      let c = all.filter(e => e.matches('input[type=file]'));
      const inDialog = c.filter(e => ds.some(x => holds(x, e)));
      if (inDialog.length) c = inDialog;
      return c.length === 1 ? c[0] : null;
    },
    mark_filled() { el.setAttribute('data-bc-filled', '1'); return true; },
    force_value() {
      const base = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement : HTMLInputElement;
      Object.getOwnPropertyDescriptor(base.prototype, 'value').set.call(el, args.value);
      for (const n of ['input', 'change', 'blur']) el.dispatchEvent(new Event(n, { bubbles: true }));
      return el.value;
    },
    popup_options() {
      const c = candidates(everything(document)).filter(e => e !== el && (roleOf(e) === 'option' ||
        (!e.matches('input, textarea, select') && closest(e, POPUP) && (closest(e, 'li') || e.__bcHand))));
      assignRefs(c);
      return c.map(e => ({ ref: attr(e, 'data-bc-ref'), label: clean(textOf(e)) })).filter(x => x.label).slice(0, 60);
    },
    find_text() {
      const q = fold(args.text);
      let all = everything(document);
      const modal = topModal(all);
      if (modal) all = all.filter(e => holds(modal, e));
      const c = candidates(all).filter(e => visible(e) || checkable(e));
      let r = c.filter(e => fold(labelOf(e)) === q);
      if (!r.length) r = c.filter(e => fold(labelOf(e)).includes(q));
      if (!r.length) {   // last resort: the innermost element with exactly that text
        r = all.filter(e => visible(e) && fold(textOf(e)) === q);
        r = r.filter(e => !r.some(o => o !== e && holds(e, o)));
      }
      assignRefs(r);
      return r.map(e => ({ ...card(e), fingerprint: fingerprint(card(e)), place: placeOf(e) })).slice(0, 12);
    },
    scroll_to_text() {
      const has = e => textOf(e).toLowerCase().includes(args.text.toLowerCase());
      const hit = everything(document).find(e => visible(e) && has(e) && ![...e.children].some(has));
      if (!hit) return '';
      hit.scrollIntoView({ block: 'center' });
      return clean(textOf(hit), 100);
    },
    scroll() {   // moves the open dialog, the page, or the largest scrolling list
      const all = everything(document), modal = topModal(all), page = document.scrollingElement || document.documentElement;
      const boxes = all.filter(e => e.scrollHeight > e.clientHeight + 40 && e.clientHeight > 150 && visible(e) &&
        /auto|scroll/.test(getComputedStyle(e).overflowY));
      const area = e => e.clientHeight * e.clientWidth;
      const x = (modal && boxes.find(e => holds(modal, e))) ||
        (page.scrollHeight > page.clientHeight + 40 ? page : boxes.sort((a, b) => area(b) - area(a))[0]) || page;
      const before = x.scrollTop;
      x.scrollTop += args.sign * x.clientHeight * 0.85;
      return { moved: Math.round(x.scrollTop - before), end: x.scrollTop + x.clientHeight >= x.scrollHeight - 5 };
    },
  };
  if (!Object.hasOwn(actions, action)) throw new Error('unknown action ' + action);
  return actions[action]();
}
