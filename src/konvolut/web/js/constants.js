// Drawing sizes in canvas units. src/konvolut/layout.py holds the same numbers (it places new topics so that the
// shapes drawn with them do not overlap): a change here is a change there, and the other way round.
export const R_K = 6, MIN_MSGS = 3, LINE_H = 14;
// The marks of a dot lie outside its circle, MARK_GAP between the circle and the mark's painted edge (its outline,
// style.css, included), so the circle stays whole: the debts badge at the upper right (-45 degrees), the reply dot
// or the "?" in its place at the lower left (135 degrees). Each *_AT is how far beyond the circle's edge the mark's
// centre lies; the places are the same whichever marks a topic has, so a mark never moves when another one comes or
// goes. The reply dot, the smaller, lies inside the circle kept for the "?".
export const MARK_GAP = 2;
export const BADGE_R = 8.5, BADGE_AT = MARK_GAP + BADGE_R + 0.75;   // outline 1.5
export const REPLY_R = 5.85, REPLY_AT = MARK_GAP + REPLY_R + 1;     // outline 2
export const ASK_R = 7, ASK_AT = MARK_GAP + ASK_R + 1;              // outline 2; a little bigger, so the "?" reads
// The label's first baseline lies LABEL_Y below the circle: its tallest letters (10 high at 13 px) with their 2 px
// outline stay below the halo of the current topic (r + 13) and, on the smallest circle (r 10.4), the lower marks.
export const LABEL_Y = 25;
// The label's font size (style.css) and the width layout.py counts for one of its letters: edges.js keeps the
// links off the labels' boxes with the same rule as layout.py.
export const LABEL_FONT = 13, CHAR_W = 0.62 * LABEL_FONT;
// The arrow-key cap of a neighbour (shown while Shift is held) sits at the upper left: its painted lower right
// corner (half its 1.3 outline, and its shadow HINT_DROP lower) on the -135 degree diagonal, MARK_GAP from the circle.
export const HINT_H = 18, HINT_W1 = 18, HINT_WN = 12, HINT_LINE = 1.3, HINT_DROP = 1.6;
// A dragged dot's centre snaps to an invisible grid of GRID canvas units, and layout.py puts new topics on it.
export const GRID = 20;
// The moving marks are drawn only, no room is kept for them (layout.py does not know them): the ring stays inside the
// halo, the wave may reach a little into the free space round the dot and passes behind the label.
// "Something here needs you" (the reply dot, the "?"): two rings in the reply colour grow from the mark's edge to
// WAVE_GROW beyond it. "The agent is working" (or background tasks run): a ring that turns, its line 2.4 wide
// (style.css), SPIN_AT beyond the circle's edge on an ordinary dot (between the dot and its marks, which are painted
// over it) and SPIN_AT_CUR on the current topic, between its selection ring (r + 4.25 .. r + 7.75) and the edge of
// its halo (r + 13).
export const WAVE_GROW = 7;
export const SPIN_AT = 3, SPIN_AT_CUR = 10.4;

// The automatic view keeps the scale in this range: below MIN_SCALE the map pans instead of shrinking.
export const MIN_SCALE = 0.8, MAX_SCALE = 1.15;

// The palette of topic colours, by the names the Settings tab gives them; style.css defines them (--col-0 ...),
// state.py counts them too (it checks the number the page sends). The families take the first FAMILY_COLORS, by
// their order in state.json; a topic's own colour may be any of them.
export const COLOR_NAMES = ['blue', 'orange', 'teal', 'lilac', 'grey', 'green', 'cyan', 'pink'];
export const FAMILY_COLORS = 5;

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
