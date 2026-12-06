// Konvolut's mod for its topic sessions: the date and time of each message (times.ts), and the list of the map's
// topics under Claude Code's prompt box: typing "#" in a topic session offers the other topics of the map, and
// after a whole topic id the three types of a reference (#id:all, #id:conclusions, #id:sometimes). Taking a row only writes text into the box: what a reference attaches to the message is the
// UserPromptSubmit hook's work (context.py), so a reference typed by hand works the same without this mod.
// Konvolut copies this folder into the map's run folder and starts every topic session with --plugin-dir; the
// session's environment names the map (KONVOLUT_HOME) and the topic (TOPIC_ID). Any failure (no map, state.json
// unreadable) gives no rows: the box must never break.
import type { PromptAutocompleteSuggestion, Register } from 'claude-code'
import { registerTimes } from './times'

type Topic = { id: string; label: string; name: string }

// what the topic of this session sees in each other topic, by the mode of its link (state.py MODES)
const LINK: Record<string, string> = {
  full_history: 'sees everything',
  conclusions_only: 'sees only conclusions',
  occasional_reference: 'occasionally looks into it',
}

// the type words the hook reads (context.py REF_TYPES) and what each attaches
const TYPES: readonly (readonly [string, string])[] = [
  ['all', 'this message: its conclusions, open debts and conversation'],
  ['conclusions', 'this message: its conclusions'],
  ['sometimes', 'this message: what it is about and where its card is'],
]

const ID = /^[a-z0-9_]+$/

function text(v: unknown, fallback: string): string {
  return typeof v === 'string' ? v : fallback
}

function topicsOf(st: unknown): { topics: Topic[]; links: Record<string, string>[] } {
  const o = (st && typeof st === 'object' ? st : {}) as Record<string, unknown>
  const topics: Topic[] = []
  for (const t of Array.isArray(o.topics) ? o.topics : []) {
    const r = (t && typeof t === 'object' ? t : {}) as Record<string, unknown>
    const id = text(r.id, '')
    if (ID.test(id)) topics.push({ id, label: text(r.label, id), name: text(r.name, '') })
  }
  const links = (Array.isArray(o.links) ? o.links : []).filter(l => l && typeof l === 'object')
  return { topics, links: links as Record<string, string>[] }
}

function byLabel(a: Topic, b: Topic): number {
  const x = a.label.toLowerCase()
  const y = b.label.toLowerCase()
  return x < y ? -1 : x > y ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0
}

function typeRows(id: string, start: string): PromptAutocompleteSuggestion[] {
  return TYPES.filter(([word]) => word.startsWith(start)).map(([word, description]) => (
    { text: '#' + id + ':' + word, description }))
}

/** The rows for a token that starts with "#": the topics it may name, or the types of a reference. */
function rows(token: string, state: unknown, me: string): PromptAutocompleteSuggestion[] {
  const { topics, links } = topicsOf(state)
  const others = topics.filter(t => t.id !== me)
  const typed = /^#([a-z0-9_]+):([A-Za-z]*)$/.exec(token)
  if (typed) {
    // "#id:" and the start of a type word: only for a topic the session may refer to
    return others.some(t => t.id === typed[1]) ? typeRows(typed[1] ?? '', (typed[2] ?? '').toLowerCase()) : []
  }
  const q = token.slice(1)
  if (q.includes(':')) return []
  const low = q.toLowerCase()
  const first = others.filter(t => t.id.startsWith(low)).sort(byLabel)
  const then = others.filter(t => !first.includes(t) && (t.label.toLowerCase().includes(low) ||
    t.name.toLowerCase().includes(low))).sort(byLabel)
  const mode = (id: string) => links.find(l => l.from === me && l.to === id)?.mode ?? ''
  // a whole id: taking its row would change nothing, so its types come first (the box asks again after a row is
  // taken, so "#garden" taken shows them next: a two-step pick that a space or any other typing ignores)
  const exact = others.find(t => t.id === q)
  return [
    ...(exact ? typeRows(exact.id, '') : []),
    ...[...first, ...then].filter(t => t !== exact).map(t => (
      { text: '#' + t.id, label: '#' + t.id, description: t.label + ' · ' + (LINK[mode(t.id)] ?? 'no link') })),
  ]
}

export const register: Register = on => {
  registerTimes(on)
  on('prompt.autocomplete', { token: /^#/ }, async ($, e, next) => {
    let mine: PromptAutocompleteSuggestion[] = []
    try {
      const home = await $.env.get('KONVOLUT_HOME')
      if (home) {
        const me = (await $.env.get('TOPIC_ID')) ?? ''
        mine = rows(e.token, JSON.parse(await $.fs.read(home.replace(/\/+$/, '') + '/state.json')), me)
      }
    } catch {
      mine = []
    }
    try {
      return { suggestions: [...mine, ...(await next(e)).suggestions] }
    } catch {
      return { suggestions: mine }
    }
  })
}
