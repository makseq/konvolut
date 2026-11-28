// What the modules of the page share. One object, so that every module reads and writes the same values.
export const store = {
  state: null,       // the last /api/state answer the map was drawn from; its topics are the drawn nodes
  version: null,     // the state.json version the map was built from
  byId: {},          // topic id -> drawn topic
  cur: null,         // current topic id
  live: {},          // the last /api/state answer: sessions, start queue, notices
  lastSig: '',       // what the last render() showed; '' forces the next one
  oldServer: false,  // the server is older than this page (its state has no version)
  pending: 0,        // move and focus requests sent and not answered yet
  dragging: null,    // the point being dragged with the mouse
  newOpen: false,    // the new-topic dialog is open
  histOpen: false,   // the conversation panel is open
  spaceDown: false,  // Space is held over the map: the mouse moves the map
};
