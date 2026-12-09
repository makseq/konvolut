// The date and time of each message in a topic session's terminal: a green line, "> 2026-10-12 23:10:20" in the
// computer's own time zone, above each of the owner's messages and above the start of each of the agent's replies.
// Claude Code keeps the time of every row in the session's transcript file (one JSON line a row, its "uuid" and
// "timestamp"), and a message row is drawn with that row's id (the render's requestId), so a resumed session shows
// the times the messages were written, not the time it was opened. The file is read once from the start and then
// only what was added to it. A row the file does not hold yet (one that has just arrived) shows the time it is
// drawn; when anything fails (no transcript, a read, the clock), the row is drawn as Claude Code draws it, with no
// time.
import type { EngineInterface, On, RenderElement } from 'claude-code'

// $.fs.read gives at most 4 MiB at a time
const CHUNK = 4000000

type Index = { path: string; size: number; rest: string; times: Map<string, number> }

let index: Index | undefined
// one reading at a time: the first drawing of a resumed session asks for every row at once
let reading: Promise<void> = Promise.resolve()

function two(n: number): string {
  return n < 10 ? '0' + n : String(n)
}

/** "YYYY-MM-DD HH:MM:SS" of epoch milliseconds, in the local time zone. */
export function stamp(ms: number): string {
  const d = new Date(ms)
  return d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate()) + ' ' +
    two(d.getHours()) + ':' + two(d.getMinutes()) + ':' + two(d.getSeconds())
}

/** Adds the uuid and time of each whole line of text to times; returns the unfinished last line. */
export function addLines(times: Map<string, number>, text: string): string {
  const lines = text.split('\n')
  const rest = lines.pop() ?? ''
  for (const line of lines) {
    if (!line.includes('"timestamp"')) continue
    try {
      const row = JSON.parse(line) as { uuid?: unknown; timestamp?: unknown }
      const ms = typeof row.timestamp === 'string' ? Date.parse(row.timestamp) : NaN
      if (typeof row.uuid === 'string' && !Number.isNaN(ms)) times.set(row.uuid, ms)
    } catch {
      // a line that is not JSON (a cut one at a range's edge holds no uuid anyway)
    }
  }
  return rest
}

async function catchUp($: EngineInterface, path: string): Promise<void> {
  if (!index || index.path !== path) index = { path, size: 0, rest: '', times: new Map() }
  const { size } = await $.fs.stat(path)
  if (size < index.size) index = { path, size: 0, rest: '', times: new Map() }     // a new file in its place
  while (index.size < size) {
    const length = Math.min(CHUNK, size - index.size)
    const text = await $.fs.read(path, { offset: index.size, length })
    index.rest = addLines(index.times, index.rest + text)
    index.size += length
  }
}

/** The session's transcript file. Claude Code can move a running session to a new file named by a new session id
 * (a fork: in one live session, after a login to the account again, the rows that followed were not found in the
 * file transcriptPath named, and showed the time they were drawn): the file of the session's current id, when it
 * is there, is taken over transcriptPath (after /branch both name the new one). Rejects when there is none. */
async function transcript($: EngineInterface): Promise<string> {
  const path = (await $.session.info()).transcriptPath
  if (!path) throw new Error('no transcript')
  try {
    const current = path.slice(0, path.lastIndexOf('/') + 1) + (await $.session.id()) + '.jsonl'
    if (current !== path && (await $.fs.stat(current)).kind === 'file') return current
  } catch {
    // no id, or no file of it: the path Claude Code gives
  }
  return path
}

/** The time of the transcript row with this id, or undefined when the file was read and does not hold it (a row
 * that has just arrived). Rejects when the session keeps no transcript or reading it failed: then no time is
 * known, and the clock's would make an old row look new. A row's id and time never change, so a known one is
 * not read again. */
async function timeOf($: EngineInterface, id: string): Promise<number | undefined> {
  const known = index?.times.get(id)
  if (known !== undefined) return known
  const path = await transcript($)
  const run = reading.then(() => catchUp($, path))
  reading = run.catch(() => undefined)        // the next reading goes on from where this one stopped
  await run
  return index?.path === path ? index.times.get(id) : undefined
}

type Site = Parameters<EngineInterface['ui']['resolve']>[0] & { requestId: string; surface: string }

// How the line goes with the row Claude Code draws (looked at in Claude Code 2.1.337):
// - 'on': the row starts with its own blank line (the person's message in both views; the opening block of a
//   reply in the normal view): the time is painted on that line, and a blank line of the mod's own goes above, so
//   the time sits on its message and not under the row before. Painted after the row, so nothing of the row covers
//   it.
// - 'above': the row starts with its text (the opening block of a reply in the detailed view, ctrl+o, where Claude
//   Code's own short time and model stand on a line of their own above it): the time goes on a line just above.
// - 'apart': rows whose shape was not looked at (a background task's notification, a message from another agent):
//   a blank line, the time, then the row, which can cover nothing.
type Place = 'on' | 'above' | 'apart'

// the clock's time each row the file does not hold was first shown with (one drawn as it arrived): a row drawn again
// (a resize, a scroll in the fullscreen layout, another view) keeps it rather than taking the time of that drawing,
// until the file holds the row and its own time
const shown = new Map<string, number>()

/** The time to show for a row: its own from the file, else the one it was first shown with, else now. Rejects as
 * timeOf does, or when the clock fails. */
async function timeFor($: EngineInterface, id: string): Promise<number> {
  const known = (await timeOf($, id)) ?? shown.get(id)
  if (known !== undefined) return known
  const now = await $.clock.now()
  const ms = shown.get(id) ?? now      // a drawing of the row that overlapped this one may have kept its time already
  shown.set(id, ms)
  return ms
}

// whether the transcript is drawn in full (the detailed view, ctrl+o, or --verbose): the person's message rows say
// so (isExpanded), a reply's rows do not, and the rows are drawn from the top, a message before its reply
let expanded = false

async function withTime($: EngineInterface, e: Site, node: RenderElement, place: Place): Promise<RenderElement> {
  if (e.surface !== 'terminal') return node
  let ms: number | undefined
  try {
    ms = await timeFor($, e.requestId)
  } catch {
    return node
  }
  const { Box, Text } = $.ui.resolve(e)
  const text = h(Text, { color: 'green' }, '> ' + stamp(ms))
  const tree = place === 'on'
    ? h(Box, { flexDirection: 'column', marginTop: 1 }, node, h(Box, { position: 'absolute', top: 0, left: 0 }, text))
    : h(Box, { flexDirection: 'column', marginTop: place === 'apart' ? 1 : 0 }, text, node)
  return (tree as RenderElement | null) ?? node
}

export function registerTimes(on: On): void {
  on('ui.render', { component: 'UserMessage' }, async ($, e, next) => {
    if (e.surface === 'terminal') expanded = e.props.isExpanded    // another surface has views of its own
    return withTime($, e, await next(e), e.props.origin.kind === 'composer' ? 'on' : 'apart')
  })
  on('ui.render', { component: 'AssistantMessage' }, async ($, e, next) => {
    const node = await next(e)
    return e.props.isFirstOfReply ? withTime($, e, node, expanded ? 'above' : 'on') : node
  })
}
