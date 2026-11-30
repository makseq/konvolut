// The moving marks of a dot, drawn the same on the map (components/MapCanvas.js) and in the legend: the ring that
// turns while the agent is working, and the wave round a mark that needs the owner. style.css moves them, colours
// them and leaves them out for a system that asks for reduced motion. They catch no pointer: a dot is as big to
// click with them as without.
import { html } from './lib.js';
import { WAVE_GROW } from './constants.js';

// The turning ring is an arc of SPIN_ARC degrees whose opacity falls from 1 at its head to almost nothing at its
// tail (a "comet"), made of SPIN_PARTS short arcs of stepped opacity: a gradient could not take the topic's colour
// from CSS. It turns clockwise, head first.
const SPIN_ARC = 300, SPIN_PARTS = 12;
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

// The turning ring of radius rad round the point (0, 0). The group also holds an invisible whole circle of the same
// radius: its box is then centred on that point, and "transform-box: fill-box; transform-origin: center" (style.css)
// turns it about the dot's centre wherever the map has been moved or zoomed.
export function spinRing(rad) {
  return html`<g className="spin">
    <circle className="spin-box" r=${rad.toFixed(2)} />
    ${arcsOf(rad).map(function (d, k) { return html`<path d=${d} opacity=${((SPIN_PARTS - k) / SPIN_PARTS).toFixed(3)} />`; })}
  </g>`;
}

// The wave round a mark of radius rad at (x, y): two rings in the reply colour, half a period apart, come out from
// under the mark and grow to `grow` beyond its edge (WAVE_GROW on the map), fading as they go.
export function waveRings(x, y, rad, grow) {
  const style = { '--wave-scale': ((rad + (grow || WAVE_GROW)) / rad).toFixed(3) };
  return [
    html`<circle className="wave" cx=${x} cy=${y} r=${String(rad)} style=${style} />`,
    html`<circle className="wave wave-2" cx=${x} cy=${y} r=${String(rad)} style=${style} />`,
  ];
}
