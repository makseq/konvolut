// Entry point of the page. The other modules set up their own event handlers when they load;
// this one loads them in order and starts polling the server.
//
//   store.js      what the modules share (map state, current topic, open dialogs)
//   constants.js  drawing sizes (in sync with layout.py) and link modes
//   dom.js        element helpers, toast        dates.js   how dates are shown
//   api.js        polling the state and applying it, sending changes to the server
//   view.js       zoom, pan and the automatic view
//   canvas.js     points, links, arrow-key caps, dragging a point
//   header.js     session counter and message bar
//   card.js       the card of the current topic
//   history.js    the conversation panel
//   new-topic.js  the new-topic dialog
//   term.js       the terminal in the map window: frames of the topic sessions, divider, hiding the map
//   keys.js       keyboard
import './view.js';
import './canvas.js';
import './card.js';
import './new-topic.js';
import './history.js';
import './keys.js';
import { poll } from './api.js';

poll();
setInterval(poll, 500);
