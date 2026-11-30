// Small line icons drawn before the words of buttons (the header, the card, the map's corner): paths on a
// 24-unit grid, stroked in the colour of the button's text. Every button keeps its word; the icon helps the
// eye find it and is hidden from screen readers. A second path, where there is one, is filled.
import { html } from './lib.js';

const PATHS = {
  plus: ['M12 5v14M5 12h14'],
  check: ['M20 6 9 17l-5-5'],                                     // done
  x: ['M18 6 6 18M6 6l12 12'],                                    // drop, remove a link
  clock: ['M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18zM12 7v5l3 2'],     // defer until
  back: ['M3 12a9 9 0 1 0 2.6-6.4L3 8M3 3v5h5'],                  // reopen, reset the view
  refresh: ['M21 12a9 9 0 1 1-2.6-6.4L21 8M21 3v5h-5'],
  read: ['M2 12.5l4.5 4.5L16 7.5M11.5 16.5l.5.5L22 7.5'],         // two ticks: mark read
  todebt: ['M4 6h11M4 12h11M4 18h7M18 14v7M14.5 17.5h7'],         // a line added to a list: make a debt
  link: ['M10 13.5a4.5 4.5 0 0 0 6.4 0l3.2-3.2a4.5 4.5 0 0 0-6.4-6.4l-1.2 1.2M14 10.5a4.5 4.5 0 0 0-6.4 0l-3.2 3.2a4.5 4.5 0 0 0 6.4 6.4l1.2-1.2'],
  list: ['M9 6h12M9 12h12M9 18h12M4 6h.01M4 12h.01M4 18h.01'],    // the legend
  up: ['M5 4h14M12 20V9M7 13l5-5 5 5'],                           // hide the map: the card goes up
  down: ['M5 20h14M12 4v11M7 11l5 5 5-5'],                        // show the map again
  chev: ['M6 9l6 6 6-6'],                                         // a chooser opens its list
  auto: ['M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z', 'M12 3a9 9 0 0 1 0 18z'],   // the colour schemes
  sun: ['M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'],
  moon: ['M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z'],
};

export function icon(name, size) {
  const p = PATHS[name], s = String(size || 14);
  return html`<svg className="ico" width=${s} height=${s} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
    <path d=${p[0]} />${p[1] ? html`<path className="ico-fill" d=${p[1]} />` : null}</svg>`;
}
