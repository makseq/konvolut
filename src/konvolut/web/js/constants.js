// Drawing sizes: keep them in sync with src/konvolut/layout.py, which places new topics so that
// the shapes drawn with these sizes do not overlap.
export const R_K = 6, MIN_MSGS = 3, BADGE_R = 8.5, NOTE_R = 6, LINE_H = 14;
export const HINT_H = 18, HINT_W1 = 18, HINT_WN = 12, HINT_MIN_R = 18;
// The "agent answered, not read yet" dot sits at the lower left of the circle, its centre REPLY_OUT beyond the
// circle's edge. With its 2 px outline it reaches r + REPLY_OUT + REPLY_R + 1 = r + 10 from the centre, inside
// the halo of the current topic (r + 13), so layout.py needs no change for it. At the smallest circle (r 10.4)
// its lowest point, outline included, is 16.6 below the centre: above the top of the label as layout.py counts
// it (17.0) and clear of the letters.
export const REPLY_R = 6.5, REPLY_OUT = 2.5;
// The "agent asks you something" dot (a "?") takes the same place, a little bigger so the "?" reads and a little
// closer in: it also reaches r + 10, and at the smallest circle its lowest point is 16.8 below the centre.
export const ASK_R = 7, ASK_OUT = 2;
// "the agent is working": rings grow from the circle's edge to this far beyond it (drawn only, no room kept)
export const PULSE_GROW = 14;

// The automatic view keeps the scale in this range: below MIN_SCALE the map pans instead of shrinking.
export const MIN_SCALE = 0.8, MAX_SCALE = 1.15;

// Link modes: how much a topic sees of a topic it links to.
export const MODES = ['full_history', 'conclusions_only', 'occasional_reference'];
export const MODE_CLS = {   // [class of a map edge, class of a sample line in the legend and the card]
  full_history: ['m-full', 'ls-full'],
  conclusions_only: ['m-concl', 'ls-concl'],
  occasional_reference: ['m-occ', 'ls-occ'],
};
// the short words fit the three-way switch of a link on the card; the same words as `konvolut new --mode`
export const MODE_SHORT = { full_history: 'all', conclusions_only: 'conclusions', occasional_reference: 'sometimes' };
export const MODE_LONG = { full_history: 'sees everything', conclusions_only: 'sees only conclusions', occasional_reference: 'occasionally looks into the data' };

// Arrow-key directions and the glyphs shown on the key caps of the map.
export const ARROWS = [['left', '←'], ['right', '→'], ['up', '↑'], ['down', '↓']];
