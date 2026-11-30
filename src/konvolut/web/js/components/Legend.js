// The legend in the corner of the map (collapsed; opened and closed by the browser itself).
import { html } from '../lib.js';
import { store } from '../store.js';
import { icon } from '../icons.js';
import { spinRing, waveRings } from '../marks.js';

export function Legend() {
  return html`<details className="legend" id="legend">
    <summary>${icon('list')}Legend</summary>
    <div className="lg-box">
      <div className="row">
        <span className="lg"><svg width="26" height="8"><line className="ls-full" x1="1" y1="4" x2="25" y2="4" /></svg>sees everything</span>
        <span className="lg"><svg width="26" height="8"><line className="ls-concl" x1="1" y1="4" x2="25" y2="4" /></svg>only conclusions</span>
        <span className="lg"><svg width="26" height="8"><line className="ls-occ" x1="2" y1="4" x2="25" y2="4" /></svg>occasionally looks into the data</span>
      </div>
      <div className="row">
        <span className="lg"><svg width="30" height="12"><path className="out" d="M1,10 H7 L12,5 H23" /><path className="arr-out" d="M19,1 L29,5 L19,9 Z" /></svg>what the current topic looks at</span>
        <span className="lg"><svg width="30" height="12"><path className="in" d="M1,10 H7 L12,5 H23" /><path className="arr-in" d="M19,1 L29,5 L19,9 Z" /></svg>who looks at it</span>
        <span className="lg"><svg width="46" height="12"><path className="in" d="M23,6 H7" /><path className="arr-in" d="M11,2 L1,6 L11,10 Z" /><path className="out" d="M23,6 H39" /><path className="arr-out" d="M35,2 L45,6 L35,10 Z" /></svg>both ways: each half is one direction</span>
        <span className="lg"><svg width="14" height="14"><circle className="ring" cx="7" cy="7" r="5.5" /></svg>current topic</span>
      </div>
      <div className="row">
        <span className="lg"><svg width="14" height="14"><circle className="bd" cx="7" cy="7" r="6.5" /><text className="bdt" x="7" y="7.5">3</text></svg>open debts</span>
        <span className="lg"><svg width="22" height="22">${waveRings('11', '11', 5, 5)}<circle className="replydot" cx="11" cy="11" r="5" /></svg>the agent answered, not read yet</span>
        <span className="lg"><svg width="24" height="24">${waveRings('12', '12', 6.5, 4.5)}<circle className="askdot" cx="12" cy="12" r="6.5" /><text className="askt" x="12" y="12.5">?</text></svg>the agent asks you something</span>
        <span className="lg"><svg width="22" height="22"><circle className="workdot" cx="11" cy="11" r="5.5" /><g transform="translate(11,11)">${spinRing(8.5)}</g></svg>the agent is working</span>
        <span className="lg"><svg width="24" height="24"><circle className="workdot" cx="12" cy="12" r="7.5" /><text className="bgt" x="12" y="12.5">2</text><g transform="translate(12,12)">${spinRing(10.5)}</g></svg>background tasks running</span>
        <span className="lg"><svg width="17" height="17"><rect className="kcs" x="1" y="2.5" width="15" height="14" rx="4" /><rect className="kc" x="1" y="1" width="15" height="14" rx="4" /><text className="kct" x="8.5" y="8">→</text></svg>where this arrow key leads (hold Shift)</span>
      </div>
      <div className="row"><span><kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> neighbouring topic; click a dot to open it, drag a dot to move it. <kbd>N</kbd> new topic. In the terminal <kbd>Ctrl+Alt</kbd>+arrows and <kbd>Ctrl+Alt+N</kbd>.</span></div>
      ${store.embedded ? html`<div className="row"><span><kbd>Ctrl+Alt+Space</kbd> keyboard from the map to the terminal and back. <kbd>M</kbd> hide or show Konvolut (the map and the card). Drag the bar between the terminal and the map to change their widths.</span></div>` : null}
      <div className="row"><span>Mouse wheel: zoom. Drag an empty spot: move the map (<kbd>Space</kbd> + drag: also from a dot). Reset view: double-click an empty spot or press <kbd>0</kbd>. Drag the bar under the map to change the heights of the map and the card.</span></div>
    </div>
  </details>`;
}
