// The only module that imports the vendored libraries (web/vendor/, see its README.md): Preact for the
// components, htm for the markup (tagged templates instead of JSX, so there is no build step).
//
// The page uses function components and hooks only, written so that a move to React stays cheap:
// replace the imports below (React, ReactDOM's createRoot, htm bound to React.createElement) and apply
// this short list of renames, which are the places where Preact core (no compat layer) and React differ:
//   - onInput on text fields (live typing) becomes onChange in React (React's onChange fires on every key);
//     onChange is used here only where the native change event is meant (select, radio buttons)
//   - onDblClick becomes onDoubleClick
//   - SVG attributes are written by their real names here (none with a dash are used at the moment);
//     React wants camelCase for those (stroke-width -> strokeWidth); viewBox, refX, markerWidth stay
//   - render(vnode, el) becomes createRoot(el).render(vnode)
//   - onWheel: React listens to the wheel as a passive event, so its preventDefault() does nothing; the
//     map's wheel handler (MapCanvas) then needs a native listener added with { passive: false } in an effect
//   - capture handlers (onPointerDownCapture, onClickCapture), className, tabIndex, maxLength,
//     noValidate, aria-* and data-* are the same in both
import { h, render, Fragment } from '../vendor/preact.js';
import { useState, useEffect, useRef, useMemo, useCallback, useLayoutEffect } from '../vendor/preact-hooks.js';
import htm from '../vendor/htm.js';

export const html = htm.bind(h);
export { h, render, Fragment, useState, useEffect, useRef, useMemo, useCallback, useLayoutEffect };
