// Small DOM helpers and the toast.
const NS = 'http://www.w3.org/2000/svg';

export function el(tag, attrs, parent) {        // an SVG element
  const e = document.createElementNS(NS, tag);
  if (attrs) for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}

export function h(tag, cls, parent, text) {     // an HTML element
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}

// fkey: a stable name, so that the focus returns to the same button after the card is redrawn
export function button(cls, text, title, fkey, onclick, parent) {
  const b = h('button', cls, parent, text);
  b.type = 'button';
  if (title) b.title = title;
  if (fkey) b.dataset.fkey = fkey;
  b.addEventListener('click', onclick);
  return b;
}

export function inField(e) {
  return !!e && (e.tagName === 'INPUT' || e.tagName === 'TEXTAREA' || e.tagName === 'SELECT' || e.isContentEditable);
}

let toastTimer = null;
export function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('is-on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(function () { t.classList.remove('is-on'); }, 3200);
}
