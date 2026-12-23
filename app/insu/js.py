"""브라우저 안에서 도는 스크립트: 누른 것 기록, 표에서 줄 찾기."""

# 줄(행) 다루기: 일반 표(tr) · role=row · 국민연금 EDI(넥사크로) 표의 gridrow
ROW_LIB = r"""
const wdRowOf = (el) => {
  for (let e = el, i = 0; e && e !== document.body && i < 14; e = e.parentElement, i++) {
    if (/gridrow_-?\d+$/.test(e.id || '')) return {row: e, kind: 'nexa'};
    if (e.tagName === 'TR') return {row: e, kind: 'tr'};
    if (e.getAttribute && e.getAttribute('role') === 'row') return {row: e, kind: 'role'};
    if (e.tagName === 'LI') return {row: e, kind: 'li'};
  }
  return null;
};
// 칸끼리 글자가 붙지 않게 (2026-12-17 + 1차) 글자 조각마다 띄어서 모은다
const wdRowText = (r) => {
  const w = document.createTreeWalker(r, NodeFilter.SHOW_TEXT);
  const out = [];
  while (w.nextNode()) {
    const p = w.currentNode.parentElement;
    if (p && !/^(SCRIPT|STYLE|OPTION)$/.test(p.tagName) && w.currentNode.data.trim()) out.push(w.currentNode.data.trim());
  }
  for (const e of r.querySelectorAll('input')) if (e.type === 'text' && e.value) out.push(e.value);
  return out.join(' ').replace(/\s+/g, ' ');
};
const wdInside = (row, el, kind) => {
  if (kind === 'nexa') {
    for (let e = el; e && e !== row; e = e.parentElement) {
      const m = /cell_-?\d+_(\d+)$/.exec(e.id || '');
      if (m) return 'cell:' + m[1];
    }
    return '';
  }
  const parts = [];
  for (let e = el; e && e !== row; e = e.parentElement) {
    let k = 1, s = e;
    while ((s = s.previousElementSibling)) if (s.tagName === e.tagName) k++;
    parts.unshift(e.tagName.toLowerCase() + ':nth-of-type(' + k + ')');
  }
  return parts.join(' > ');
};
"""

RECORDER_JS = r"""
(() => {
  if (window.__wdRecInstalled) return;
  window.__wdRecInstalled = true;
  """ + ROW_LIB + r"""
  const post = (o) => {
    for (const w of [window, window.parent, window.top]) {
      try { if (w && w.__wdRecord) { w.__wdRecord(o); return; } } catch (e) {}
    }
  };
  const realPrint = window.print;
  try { window.print = function () { post({type: 'print'}); }; } catch (e) {}
  // 열 때마다 바뀌는 번호 id는 쓰지 않는다 (넥사크로 id는 메뉴 번호가 들어 있어도 늘 같음)
  const stableId = (id) => !!id && (/^mainframe/.test(id) ? !/\d{9,}/.test(id)
      : !/uuid|^\d|\d{5,}|^_|^ext-|^gen/i.test(id));
  const esc = (s) => (window.CSS && CSS.escape) ? CSS.escape(s) : s.replace(/([^\w-])/g, '\\$1');
  const path = (el) => {
    const parts = [];
    let e = el;
    for (let depth = 0; e && e.nodeType === 1 && depth < 14; depth++) {
      if (stableId(e.id)) { parts.unshift('#' + esc(e.id)); return parts.join(' > '); }
      const n = e.getAttribute('name');
      if (n && depth === 0 && /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(e.tagName)) {
        return e.tagName.toLowerCase() + '[name="' + n.replace(/"/g, '\\"') + '"]';
      }
      if (e === document.body) { parts.unshift('body'); return parts.join(' > '); }
      let k = 1, sib = e;
      while ((sib = sib.previousElementSibling)) if (sib.tagName === e.tagName) k++;
      parts.unshift(e.tagName.toLowerCase() + ':nth-of-type(' + k + ')');
      e = e.parentElement;
    }
    return '';
  };
  const CLICKABLE = /^(A|BUTTON|INPUT|SELECT|LABEL|IMG)$/;
  const pick = (el) => {
    let e = el;
    for (let i = 0; i < 4 && e && e !== document.body; i++) {
      if (CLICKABLE.test(e.tagName) || e.getAttribute('role') === 'button' || e.onclick
          || e.getAttribute('onclick')) return e;
      e = e.parentElement;
    }
    return el;
  };
  const txt = (el) => {
    const t = ((el.innerText || '') + '').trim().replace(/\s+/g, ' ');
    const v = t || (el.tagName === 'INPUT' && /checkbox|radio/.test(el.type) ? '' : el.value)
              || el.getAttribute('title') || el.getAttribute('alt') || '';
    return v.length > 40 ? '' : v;
  };
  const TEXTLIKE = /^(text|password|search|tel|number|email|date|month)$/i;
  const isText = (el) => (el.tagName === 'INPUT' && TEXTLIKE.test(el.type || 'text')) || el.tagName === 'TEXTAREA';
  const info = (t) => {
    const el = pick(t);
    if (isText(el) || el.tagName === 'SELECT') return null;
    const o = {type: 'click', sel: path(el), text: txt(el)};
    const r = wdRowOf(el);
    if (r) { o.row = wdRowText(r.row).slice(0, 600); o.kind = r.kind; o.inside = wdInside(r.row, el, r.kind); }
    return o;
  };
  // 누르는 순간의 정보를 잡아 둔다: 넥사크로 화면은 누르자마자 창이 닫혀 click 이 안 올 수 있음
  let pend = null;
  const down = (ev) => {
    pend = null;
    if (!ev.isTrusted || !(ev.target instanceof Element) || ev.button) return;
    const o = info(ev.target);
    if (o) pend = {o, el: ev.target};
  };
  const up = () => {
    const p = pend;
    if (p) setTimeout(() => { if (pend === p) { pend = null; if (!p.el.isConnected) post(p.o); } }, 350);
  };
  const click = (ev) => {
    if (!ev.isTrusted || !(ev.target instanceof Element)) return;
    const p = pend;
    pend = null;
    const o = p ? p.o : (ev.detail === 0 && ev.target.tagName !== 'INPUT' ? info(ev.target) : null);
    if (o) post(o);
  };
  const before = new WeakMap();
  const focus = (ev) => { const el = ev.target; if (el instanceof Element && isText(el)) before.set(el, el.value); };
  const fill = (el) => {
    if (before.has(el) && before.get(el) === el.value) return;
    before.set(el, el.value);
    if ((el.type || '').toLowerCase() === 'password') post({type: 'secret', sel: path(el)});
    else post({type: 'fill', sel: path(el), value: el.value});
  };
  const change = (ev) => {
    const el = ev.target;
    if (!(el instanceof Element)) return;
    if (el.tagName === 'SELECT') {
      const o = el.options[el.selectedIndex];
      post({type: 'select', sel: path(el), value: el.value, text: o ? o.text.trim() : ''});
    } else if (isText(el)) fill(el);
  };
  const blur = (ev) => { const el = ev.target; if (el instanceof Element && isText(el) && before.has(el)) fill(el); };
  const key = (ev) => {
    if (ev.key !== 'Enter') return;
    const el = ev.target;
    if (el instanceof Element && isText(el) && (el.type || '').toLowerCase() !== 'password') {
      before.set(el, el.value);
      post({type: 'press', sel: path(el), key: 'Enter', value: el.value});
    }
  };
  const L = [['pointerdown', down], ['pointerup', up], ['click', click], ['focusin', focus], ['change', change],
             ['focusout', blur], ['keydown', key]];
  for (const [n, f] of L) window.addEventListener(n, f, true);
  window.__wdOff = () => {
    for (const [n, f] of L) window.removeEventListener(n, f, true);
    try { window.print = realPrint; } catch (e) {}
    window.__wdRecInstalled = false;
  };
})();
"""

# 보이는 줄들의 글자: [{i, text}] (안쪽에 또 줄이 있는 바깥 틀은 뺌)
LIST_ROWS_JS = r"""
(kind) => {
  """ + ROW_LIB + r"""
  document.querySelectorAll('[data-wd-row]').forEach(e => e.removeAttribute('data-wd-row'));
  const q = {tr: 'tr', role: '[role=row]', li: 'li', nexa: '[id*="gridrow_"]'}[kind] || 'tr';
  const out = [];
  let i = 0;
  for (const e of document.querySelectorAll(q)) {
    if (kind === 'nexa' && !/gridrow_-?\d+$/.test(e.id)) continue;
    if (e.offsetWidth < 1 || e.offsetHeight < 1 || e.querySelector(q === '[id*="gridrow_"]' ? 'tr' : q)) continue;
    e.setAttribute('data-wd-row', String(i));
    out.push({i, text: wdRowText(e).slice(0, 600)});
    i++;
  }
  return out;
}
"""

# 고른 줄에서 누를 곳에 표시
MARK_IN_ROW_JS = r"""
([i, inside]) => {
  document.querySelectorAll('[data-wd-hit]').forEach(e => e.removeAttribute('data-wd-hit'));
  const row = document.querySelector('[data-wd-row="' + i + '"]');
  if (!row) return false;
  let el = null;
  if (inside.startsWith('cell:')) {
    const c = inside.slice(5);
    el = [...row.querySelectorAll('[id*="cell_"]')].find(e => new RegExp('cell_-?\\d+_' + c + '$').test(e.id));
  } else if (inside) {
    try { el = row.querySelector(':scope > ' + inside); } catch (e) {}
    if (!el) return false;
  }
  (el || row).setAttribute('data-wd-hit', '1');
  return true;
}
"""

# 로그인 표시: 글자와 그림 설명(alt)까지 (건강보험 EDI는 단추가 그림)
LOGIN_STATE_JS = r"""
() => {
  let t = (document.body && document.body.innerText) || '';
  for (const e of document.querySelectorAll('img[alt],input[value],[title]'))
    t += '\n' + (e.getAttribute('alt') || '') + ' ' + (e.type === 'button' || e.type === 'submit' ? e.value : '')
         + ' ' + (e.getAttribute('title') || '');
  return {out: /로그\s*아웃/.test(t), inn: /로그\s*인/.test(t)};
}
"""

# 화면 글자 + 입력칸에 들어 있는 값
PAGE_TEXT_JS = r"""
() => {
  let t = (document.body && document.body.innerText) || '';
  for (const e of document.querySelectorAll('input')) {
    if (e.type !== 'password' && e.type !== 'hidden' && e.offsetWidth > 0) t += '\n' + e.value;
  }
  return t;
}
"""
