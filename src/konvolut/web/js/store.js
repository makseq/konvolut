// What the components share: one plain object. setState(patch) changes it and redraws the page
// (App re-renders the whole tree from it; DOM nodes, focus and typed text survive, because the
// lists are keyed). Fields marked "not drawn" are changed directly, without a redraw.
import { useState, useLayoutEffect } from './lib.js';

export const store = {
  live: null,        // the last /api/state answer applied: canvas, families, links, sessions, start queue, notice
  version: null,     // the state.json version the drawn topics were built from
  topics: [],        // the drawn topics: rebuilt when the version changes, otherwise live numbers updated in place
  byId: {},          // topic id -> drawn topic
  cur: null,         // current topic id
  oldServer: false,  // the server is older than this page (its state has no version)
  embedded: false,   // the terminal is in the map window (the state's "term" says so): the terminal pane shows
  mapHidden: false,  // with the terminal in the window: the map side is hidden, the terminal takes the window
  serverDown: false, // the last poll got no answer
  card: null,        // the card on screen: the last /api/card answer or card-change answer applied
  cardMsg: null,     // a message line above the card (null: none; '' shows an empty line, as before)
  hist: null,        // the conversation panel: {id, req} while loading, then {id, req, res} or {..., error}
  newOpen: false,    // the new-topic dialog is open
  newN: 0,           // how many times it was opened (each opening clears its error and focuses the name)
  newLabel: '',      // the current topic when it was opened
  histOpen: false,   // the conversation panel is open
  hints: false,      // Shift is held: the arrow-key caps show at the neighbours
  spaceDown: false,  // Space is held over the map: the mouse moves the map
  panning: false,    // the map is being moved with the mouse (grabbing cursor)
  manualView: false, // the view was zoomed or moved by hand: "Reset view" shows
  toast: '',         // the text of the toast
  toastOn: false,    // the toast shows
  pending: 0,        // not drawn: move and focus requests sent and not answered yet
  dragging: null,    // not drawn: the point being dragged with the mouse
};

const subs = new Set();

export function setState(patch) {
  Object.assign(store, patch);
  subs.forEach(function (f) { f(); });
}

export function subscribe(f) {
  subs.add(f);
  return function () { subs.delete(f); };
}

// the component re-renders after every setState (App uses it; the rest of the tree follows App)
export function useStore() {
  const [, bump] = useState(0);
  // a layout effect: subscribed right after the first render, before main.js sends the first poll
  useLayoutEffect(function () { return subscribe(function () { bump(function (n) { return n + 1; }); }); }, []);
  return store;
}
