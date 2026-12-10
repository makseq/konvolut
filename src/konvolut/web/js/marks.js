// The moving marks of a dot, drawn the same on the map (components/MapCanvas.js) and in the legend: the ring that
// turns while the agent is working, and the wave round a mark that needs the owner. style.css moves them, colours
// them and leaves them out for a system that asks for reduced motion. They catch no pointer: a dot is as big to
// click with them as without.
//
// What moves is an HTML <div> in a <foreignObject> at the mark's place in the SVG; the drawing inside it (a small
// SVG of its own) holds still. Chrome turns and grows such a div on its compositor thread: the page is not styled,
// laid out and painted again for each frame. A moving SVG element was all that on every display refresh, as Chrome
// leaves the moving of SVG elements to the page when the screen is scaled (device scale factor not 1). Being in the
// map's SVG, the marks follow the map moved or zoomed and a dragged dot by themselves, and lie in its order.
import { html } from './lib.js';
import { WAVE_GROW } from './constants.js';

// The turning ring is an arc of SPIN_ARC degrees whose opacity falls from 1 at its head to almost nothing at its
// tail (a "comet"), made of SPIN_PARTS short arcs of stepped opacity: a gradient could not take the topic's colour
// from CSS. It turns clockwise, head first. SPIN_EDGE is the room kept round the circle in the mark's box: half the
// line (2.4 wide, style.css) and a little for its smoothed edge.
const SPIN_ARC = 300, SPIN_PARTS = 12, SPIN_EDGE = 1.7;
const spinPaths = Object.create(null);     // radius -> the arcs' paths, worked out once (the map redraws every second)

function arcsOf(rad) {
  const key = rad.toFixed(2);
  if (spinPaths[key]) return spinPaths[key];
  const step = SPIN_ARC / SPIN_PARTS;
  // a point of the circle, a degrees clockwise from the top
  const at = function (a) {
    const v = a * Math.PI / 180;
    return (rad * Math.sin(v)).toFixed(2) + ',' + (-rad * Math.cos(v)).toFixed(2);
  };
  const r = rad.toFixed(2), out = [];
  // part k runs from its end nearer the tail to its end nearer the head (at the top), clockwise
  for (let k = 0; k < SPIN_PARTS; k++) out.push('M' + at(-(k + 1) * step) + ' A' + r + ',' + r + ' 0 0 1 ' + at(-k * step));
  return (spinPaths[key] = out);
}

// A square box of half side b centred on (x, y), for a <foreignObject> and the SVG inside it
function box(x, y, b) {
  return { x: (x - b).toFixed(2), y: (y - b).toFixed(2), side: (2 * b).toFixed(2), view: [-b, -b, 2 * b, 2 * b].map(function (v) { return v.toFixed(2); }).join(' ') };
}

// The turning ring of radius rad round the point (0, 0). The div turns about its middle, which is that point.
export function spinRing(rad) {
  const b = box(0, 0, rad + SPIN_EDGE);
  return html`<foreignObject className="spin" x=${b.x} y=${b.y} width=${b.side} height=${b.side}>
    <div className="spin-turn">
      <svg viewBox=${b.view}>
        ${arcsOf(rad).map(function (d, k) { return html`<path d=${d} opacity=${((SPIN_PARTS - k) / SPIN_PARTS).toFixed(3)} />`; })}
      </svg>
    </div>
  </foreignObject>`;
}

// The wave round a mark of radius rad at (x, y): two rings in the reply colour, half a period apart, come out from
// under the mark and grow to `grow` beyond its edge (WAVE_GROW on the map), fading as they go. Each ring is drawn
// at its full size and shrunk to the mark's edge when it starts (--wave-from, style.css), so its line grows with it.
// The line is 2 wide where the ring is seen most, about 45% of its way out (its strength over its way, weighted):
// thinner as it comes out from under the mark, thicker as it fades.
export function waveRings(x, y, rad, grow) {
  const g = grow || WAVE_GROW, full = rad + g, line = 2 * full / (rad + 0.45 * g);
  const b = box(+x, +y, full + line / 2 + 0.5);
  const style = { '--wave-from': (rad / full).toFixed(3), '--wave-line': line.toFixed(2) };
  const ring = function (cls) {
    return html`<foreignObject className=${cls} x=${b.x} y=${b.y} width=${b.side} height=${b.side} style=${style}>
      <div className="wave-ring">
        <svg viewBox=${b.view}><circle r=${full.toFixed(2)} /></svg>
      </div>
    </foreignObject>`;
  };
  return [ring('wave'), ring('wave wave-2')];
}

// The frame-rate cap of the moving marks. 0: smooth, a new position on every display refresh, and the compositor
// draws the window as often (120 times a second on a 120 Hz screen) while a mark is shown. 30 or 60: that many
// positions a second (the marks move in that many steps), and the window is drawn only that often, which costs
// less. The marks then all step on one beat, counted from the page clock's zero: marks that started at different
// moments would step on beats of their own, and the window would be drawn for each of them. Take a rate whose step
// fits both periods (1.3 s and 2.4 s) a whole number of times, as 30 and 60 do.
const MARK_FPS = 30;
if (MARK_FPS) {
  document.addEventListener('animationstart', function (e) {
    if (e.animationName !== 'spin' && e.animationName !== 'wave') return;
    e.target.getAnimations().forEach(function (a) {
      const t = a.effect.getTiming();
      if (a.animationName !== e.animationName || t.easing !== 'linear') return;
      a.effect.updateTiming({ easing: 'steps(' + Math.round(t.duration * MARK_FPS / 1000) + ')' });
      a.startTime = 0;
    });
  });
}
