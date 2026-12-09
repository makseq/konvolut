// claude plugin test on this folder (tests/test_claude_mod.py runs it): the date and time line above the messages,
// from an invented transcript served through $.fs.stat and $.fs.read, and the session's path from $.session.info.
import type { On, PromptOrigin } from 'claude-code'
import { type Engine, expect, mock, test } from 'claude-code/testing'
import { addLines, stamp } from './times'

// epoch milliseconds of a local date and time, so the expected text holds in any time zone
function local(y: number, mo: number, d: number, h: number, mi: number, s: number): number {
  return new Date(y, mo - 1, d, h, mi, s).getTime()
}

function row(uuid: string, ms: number, type = 'user'): string {
  return JSON.stringify({ parentUuid: null, type, message: { role: type, content: 'x' }, uuid,
    timestamp: new Date(ms).toISOString() })
}

const SOW = local(2026, 10, 12, 23, 10, 20)
const REPLY = local(2026, 10, 12, 23, 10, 31)

/** A transcript file at path whose text the test may change; its size is its length (ASCII text). */
function transcript(on: On, path: string, file: { text: string }) {
  on('session.info', () => ({ value: { transcriptPath: path } }))
  on('fs.stat', (_, e) => e.path === path
    ? { value: { kind: 'file' as const, size: file.text.length, mtimeMs: 0, isLink: false } }
    : { deny: 'no such file' })
  on('fs.read', (_, e) => {
    if (e.path !== path) return { deny: 'no such file' }
    const offset = e.offset ?? 0
    const length = Math.min(e.length ?? file.text.length, 4 * 1024 * 1024)
    return { value: file.text.slice(offset, offset + length) }
  })
}

async function user($: Engine, requestId: string, surface: 'terminal' | 'desktop' = 'terminal', isExpanded = false,
  origin: PromptOrigin = { kind: 'composer' }) {
  return $.ui.mount({ plugin: 'konvolut', surface, component: 'UserMessage', requestId,
    props: { text: 'Plant the beans', origin, isExpanded } })
}

async function reply($: Engine, requestId: string, isFirstOfReply: boolean) {
  return $.ui.mount({ plugin: 'konvolut', surface: 'terminal', component: 'AssistantMessage', requestId,
    props: { text: 'Planted.', isFirstOfReply } })
}

async function shown($: Engine, ui: { findAll: Awaited<ReturnType<typeof user>>['findAll'] }): Promise<string[]> {
  return (await ui.findAll({ type: 'Text' })).filter(t => t.props.color === 'green').map(t => t.text)
}

test('a date and time is the local "YYYY-MM-DD HH:MM:SS"', () => {
  expect(stamp(SOW)).toBe('2026-10-12 23:10:20')
  expect(stamp(local(2027, 1, 2, 3, 4, 5))).toBe('2027-01-02 03:04:05')
})

test('the rows of a transcript text give their times; the unfinished last line is handed back', () => {
  const times = new Map<string, number>()
  const rest = addLines(times, [row('u1', SOW), 'not json "timestamp"', '{"type":"mode","mode":"x"}',
    JSON.stringify({ uuid: 'u2', timestamp: 'no time' }), row('a1', REPLY, 'assistant'),
    '{"uuid":"u3","times'].join('\n'))
  expect([...times.entries()]).toEqual([['u1', SOW], ['a1', REPLY]])
  expect(rest).toBe('{"uuid":"u3","times')
})

test('a message and the start of a reply show the time of their transcript row in green', async ($, on) => {
  transcript(on, '/s/one.jsonl', { text: [row('u1', SOW), row('a1', REPLY, 'assistant'),
    row('a2', REPLY, 'assistant'), ''].join('\n') })
  const ask = await user($, 'u1')
  expect(await shown($, ask)).toEqual(['> 2026-10-12 23:10:20'])
  expect((await ask.drawn()).type).toBe('Box')
  expect(await shown($, await reply($, 'a1', true))).toEqual(['> 2026-10-12 23:10:31'])
  // the rest of a reply (a block that does not open it) gets no line of its own
  expect(await shown($, await reply($, 'a2', false))).toEqual([])
})

type Tree = { type: string; props?: Record<string, unknown>; children?: Tree[] }

/** Where the line is drawn: painted on the row's own first line, on a line just above the row, or apart. */
async function place(ui: { drawn: () => Promise<unknown> }): Promise<string> {
  const t = await ui.drawn() as Tree
  const kids = t.children ?? []
  if (t.type !== 'Box') return 'none'
  const over = kids[1]?.props ?? {}
  if (kids[1]?.type === 'Box' && over.position === 'absolute') {
    // on the row's first line: at its top left corner, painted after the row
    return (over.top === 0 && over.left === 0 && kids[0]?.type !== 'Text' ? 'on ' : 'on? ') + String(t.props?.marginTop)
  }
  return (kids[0]?.type === 'Text' ? 'above ' : '? ') + String(t.props?.marginTop ?? 0)
}

test('the line takes the blank first line of a message and of a reply in the normal view', async ($, on) => {
  transcript(on, '/s/places.jsonl', { text: [row('u1', SOW), row('a1', REPLY, 'assistant'), ''].join('\n') })
  expect(await place(await user($, 'u1'))).toBe('on 1')
  expect(await place(await reply($, 'a1', true))).toBe('on 1')
})

test('in the detailed view a reply starts with its text: the line goes just above it', async ($, on) => {
  transcript(on, '/s/detailed.jsonl', { text: [row('u1', SOW), row('a1', REPLY, 'assistant'),
    row('a1b', REPLY, 'assistant'), row('u2', SOW), row('a2', REPLY, 'assistant'), ''].join('\n') })
  expect(await place(await user($, 'u1', 'terminal', true))).toBe('on 1')
  expect(await place(await reply($, 'a1', true))).toBe('above 0')
  // a message drawn on another surface (a remote app) says nothing of the terminal's view
  await user($, 'd1', 'desktop')
  expect(await place(await reply($, 'a1b', true))).toBe('above 0')
  // back in the normal view, the next message says so
  expect(await place(await user($, 'u2'))).toBe('on 1')
  expect(await place(await reply($, 'a2', true))).toBe('on 1')
})

test('a row of another kind (a background task\'s notification) gets the line apart from it', async ($, on) => {
  transcript(on, '/s/apart.jsonl', { text: row('n1', SOW) + '\n' })
  const ui = await user($, 'n1', 'terminal', false, { kind: 'task-notification' })
  expect(await place(ui)).toBe('above 1')
  expect(await shown($, ui)).toEqual(['> 2026-10-12 23:10:20'])
})

test('a row the file does not hold yet shows the time it is drawn; a row added later is read on', async ($, on) => {
  const file = { text: row('u1', SOW) + '\n' }
  transcript(on, '/s/two.jsonl', file)
  mock.clock(on, { now: local(2026, 12, 6, 1, 32, 55) })
  expect(await shown($, await user($, 'u1'))).toEqual(['> 2026-10-12 23:10:20'])
  expect(await shown($, await user($, 'new'))).toEqual(['> 2026-12-06 01:32:55'])
  file.text += row('u2', REPLY) + '\n'
  expect(await shown($, await user($, 'u2'))).toEqual(['> 2026-10-12 23:10:31'])
})

test('a row drawn again keeps the time it was first shown with, also one the file does not hold', async ($, on) => {
  const file = { text: row('k1', SOW) + '\n' }
  transcript(on, '/s/again.jsonl', file)
  const clock = mock.clock(on, { now: local(2026, 12, 9, 0, 12, 6) })
  const fresh = await reply($, 'k2', true)
  expect(await shown($, fresh)).toEqual(['> 2026-12-09 00:12:06'])
  await clock.advance(7 * 3600 * 1000)                    // the owner comes back in the morning; the row is drawn again
  await fresh.redraw()
  expect(await shown($, fresh)).toEqual(['> 2026-12-09 00:12:06'])
  const old = await user($, 'k1')
  await old.redraw()
  expect(await shown($, old)).toEqual(['> 2026-10-12 23:10:20'])
  // once the file holds the row, its own time is shown
  file.text += row('k2', local(2026, 12, 9, 0, 12, 5), 'assistant') + '\n'
  await fresh.redraw()
  expect(await shown($, fresh)).toEqual(['> 2026-12-09 00:12:05'])
})

test('two drawings of a row at once show the same time, the one kept first', async ($, on) => {
  transcript(on, '/s/overlap.jsonl', { text: row('m1', SOW) + '\n' })
  let calls = 0
  let release = () => {}
  const held = new Promise<void>(r => { release = r })
  on('clock.now', async () => {
    calls += 1
    if (calls === 1) {
      await held                                          // the first drawing's clock answers last
      return { value: local(2026, 12, 9, 0, 12, 7) }
    }
    release()
    return { value: local(2026, 12, 9, 0, 12, 6) }
  })
  // a message and a reply block drawn with the same id at once: both ask for its time before either has it
  const [a, b] = await Promise.all([user($, 'm2'), reply($, 'm2', true)])
  expect([...await shown($, a), ...await shown($, b)]).toEqual(Array(2).fill('> 2026-12-09 00:12:06'))
  await a.redraw()
  expect(await shown($, a)).toEqual(['> 2026-12-09 00:12:06'])
})

test('after a fork the session goes on in the file of its new id, though transcriptPath names the old one',
  async ($, on) => {
    const files: Record<string, string> = { '/s/p/old.jsonl': row('o1', SOW) + '\n',
      '/s/p/new.jsonl': row('o1', SOW) + '\n' + row('f1', REPLY, 'assistant') + '\n' }
    on('session.info', () => ({ value: { transcriptPath: '/s/p/old.jsonl' } }))
    on('session.id', () => ({ value: 'new' }))
    on('fs.stat', (_, e) => e.path in files
      ? { value: { kind: 'file' as const, size: (files[e.path] ?? '').length, mtimeMs: 0, isLink: false } }
      : { deny: 'no such file' })
    on('fs.read', (_, e) => {
      const text = files[e.path]
      return text === undefined ? { deny: 'no such file' }
        : { value: text.slice(e.offset ?? 0, (e.offset ?? 0) + (e.length ?? text.length)) }
    })
    expect(await shown($, await reply($, 'f1', true))).toEqual(['> 2026-10-12 23:10:31'])
  })

test('a session id with no file of its own leaves the file transcriptPath names', async ($, on) => {
  transcript(on, '/s/q/kept.jsonl', { text: row('q1', SOW) + '\n' })
  on('session.id', () => ({ value: 'elsewhere' }))
  expect(await shown($, await user($, 'q1'))).toEqual(['> 2026-10-12 23:10:20'])
})

test('a transcript larger than one read is read in ranges, a row across their edge included', async ($, on) => {
  const filler = JSON.stringify({ type: 'attachment', note: 'seed '.repeat(2000) }) + '\n'
  let before = ''
  while (before.length + filler.length < 3990000) before += filler
  // a last line that ends 50 bytes before the edge of the first range (4,000,000 bytes): the next row crosses it
  const pad = JSON.stringify({ type: 'attachment', note: '' })
  before += pad.slice(0, -2) + 'p'.repeat(4000000 - 50 - before.length - pad.length - 1) + '"}\n'
  const edge = row('edge', SOW)
  expect([before.length, before.length + edge.length > 4000000]).toEqual([4000000 - 50, true])
  transcript(on, '/s/big.jsonl', { text: before + edge + '\n' + filler.repeat(20) + row('last', REPLY) + '\n' })
  expect(await shown($, await user($, 'edge'))).toEqual(['> 2026-10-12 23:10:20'])
  expect(await shown($, await user($, 'last'))).toEqual(['> 2026-10-12 23:10:31'])
})

test('a transcript replaced by a shorter one is read again from its start', async ($, on) => {
  const file = { text: row('u1', SOW) + '\n' + row('u2', SOW) + '\n' }
  transcript(on, '/s/three.jsonl', file)
  expect(await shown($, await user($, 'u1'))).toEqual(['> 2026-10-12 23:10:20'])
  file.text = row('n1', REPLY) + '\n'
  expect(await shown($, await user($, 'n1'))).toEqual(['> 2026-10-12 23:10:31'])
})

test('no line where the transcript cannot be read: no time is known, the clock\'s would make the row look new',
  async ($, on) => {
    on('session.info', () => ({ value: { transcriptPath: '/s/four.jsonl' } }))
    on('fs.stat', () => ({ deny: 'no such file' }))
    mock.clock(on, { now: local(2026, 12, 6, 1, 32, 55) })
    const ui = await user($, 'u1')
    expect(await shown($, ui)).toEqual([])
    expect((await ui.drawn()).type).not.toBe('Box')
  })

test('no line in a session that keeps no transcript', async ($, on) => {
  on('session.info', () => ({ value: { transcriptPath: '' } }))
  mock.clock(on, { now: local(2026, 12, 6, 1, 32, 55) })
  expect(await shown($, await user($, 'u1'))).toEqual([])
})

test('no line when the clock fails for a row not yet in the file', async ($, on) => {
  transcript(on, '/s/six.jsonl', { text: row('u1', SOW) + '\n' })
  on('clock.now', () => { throw new Error('no clock') })
  expect(await shown($, await user($, 'new'))).toEqual([])
})

test('a reading that failed is tried again by the next row', async ($, on) => {
  const file = { text: row('u1', SOW) + '\n' }
  let fail = true
  on('session.info', () => ({ value: { transcriptPath: '/s/seven.jsonl' } }))
  on('fs.stat', () => fail ? { deny: 'busy' } : { value: { kind: 'file' as const, size: file.text.length, mtimeMs: 0,
    isLink: false } })
  on('fs.read', (_, e) => ({ value: file.text.slice(e.offset ?? 0, (e.offset ?? 0) + (e.length ?? file.text.length)) }))
  expect(await shown($, await user($, 'u1'))).toEqual([])
  fail = false
  expect(await shown($, await reply($, 'u1', true))).toEqual(['> 2026-10-12 23:10:20'])
})

test('no line on a surface other than the terminal', async ($, on) => {
  transcript(on, '/s/five.jsonl', { text: row('u1', SOW) + '\n' })
  expect(await shown($, await user($, 'u1', 'desktop'))).toEqual([])
})
