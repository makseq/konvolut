// The toast: a short message in the upper right corner for about three seconds.
import { html } from '../lib.js';
import { store, setState } from '../store.js';

let timer = null;

export function toast(msg) {
  setState({ toast: msg, toastOn: true });
  clearTimeout(timer);
  timer = setTimeout(function () { setState({ toastOn: false }); }, 3200);
}

export function Toast() {
  return html`<div className=${store.toastOn ? 'toast is-on' : 'toast'} id="toast" role="status">${store.toast}</div>`;
}
