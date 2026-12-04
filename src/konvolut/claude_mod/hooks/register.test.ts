// claude plugin test on this folder (tests/test_claude_mod.py runs it): the rows the list offers for a token,
// from an invented map read through $.fs.read, with the session's environment from mock.env.
import type { On, PromptAutocompleteInput, PromptAutocompleteResult } from 'claude-code'
import { type Engine, expect, mock, test } from 'claude-code/testing'

const HOME = '/maps/demo'
const STATE = {
  topics: [
    { id: 'garden', label: 'Garden', name: 'Garden: beds, soil and watering' },
    { id: 'kitchen', label: 'Kitchen', name: 'Kitchen: layout and appliances' },
    { id: 'attic', label: 'Attic', name: 'Attic' },
    { id: 'shed', label: 'Shed', name: 'Shed: tools and the bicycle' },
    { id: 'garden_tools', label: 'Tools', name: 'Tools for the garden' },
  ],
  links: [
    { from: 'kitchen', to: 'garden', mode: 'full_history' },
    { from: 'kitchen', to: 'attic', mode: 'conclusions_only' },
    { from: 'kitchen', to: 'shed', mode: 'occasional_reference' },
    { from: 'garden', to: 'kitchen', mode: 'conclusions_only' },
  ],
}

function map(on: On, env: Record<string, string> = { KONVOLUT_HOME: HOME, TOPIC_ID: 'kitchen' }) {
  mock.env(on, env)
  on('fs.read', (_, e) => e.path === HOME + '/state.json' ? { value: JSON.stringify(STATE) } : { deny: 'no such file' })
  // the engine's own rows are not on this event: nothing beneath the plugin
  on('prompt.autocomplete', () => ({ suggestions: [] }))
}

// a test's $ raises prompt.autocomplete as the prompt box does, though the declarations of Claude Code 2.1.333 leave
// it out of the calls on $
type Complete = (e: PromptAutocompleteInput) => Promise<PromptAutocompleteResult>

function complete($: Engine, e: PromptAutocompleteInput) {
  return ($.prompt as unknown as { autocomplete: Complete }).autocomplete(e)
}

async function texts($: Engine, token: string) {
  const r = await complete($, { text: 'see ' + token, cursor: 4 + token.length, token, start: 4 })
  return r.suggestions.map(s => s.text)
}

test('"#" lists the other topics by label, each with what this topic sees in it', async ($, on) => {
  map(on)
  const r = await complete($, { text: '#', cursor: 1, token: '#', start: 0 })
  expect(r.suggestions).toEqual([
    { text: '#attic', label: '#attic', description: 'Attic · sees only conclusions' },
    { text: '#garden', label: '#garden', description: 'Garden · sees everything' },
    { text: '#shed', label: '#shed', description: 'Shed · occasionally looks into it' },
    { text: '#garden_tools', label: '#garden_tools', description: 'Tools · no link' },
  ])
})

test('ids that start with the typed text come first, then labels and names that contain it', async ($, on) => {
  map(on)
  expect(await texts($, '#ga')).toEqual(['#garden', '#garden_tools'])
  expect(await texts($, '#Too')).toEqual(['#shed', '#garden_tools'])
  expect(await texts($, '#bicycle')).toEqual(['#shed'])
  expect(await texts($, '#s')).toEqual(['#shed', '#garden', '#garden_tools'])
})

test('the session\'s own topic is left out', async ($, on) => {
  map(on)
  expect(await texts($, '#kit')).toEqual([])
  expect(await texts($, '#kitchen:')).toEqual([])
})

test('a whole id offers the three types first, then the other matches', async ($, on) => {
  map(on)
  const r = await complete($, { text: '#garden', cursor: 7, token: '#garden', start: 0 })
  expect(r.suggestions.slice(0, 3)).toEqual([
    { text: '#garden:all', description: 'this message: its conclusions, open debts and conversation' },
    { text: '#garden:conclusions', description: 'this message: its conclusions' },
    { text: '#garden:sometimes', description: 'this message: what it is about and where its card is' },
  ])
  expect(r.suggestions.slice(3).map(s => s.text)).toEqual(['#garden_tools'])
})

test('"#id:" and the start of a type word filter the types', async ($, on) => {
  map(on)
  expect(await texts($, '#garden:')).toEqual(['#garden:all', '#garden:conclusions', '#garden:sometimes'])
  expect(await texts($, '#garden:c')).toEqual(['#garden:conclusions'])
  expect(await texts($, '#garden:S')).toEqual(['#garden:sometimes'])
  expect(await texts($, '#garden:x')).toEqual([])
  expect(await texts($, '#nothing:a')).toEqual([])
})

test('a token no topic matches gives no rows', async ($, on) => {
  map(on)
  expect(await texts($, '#123')).toEqual([])
  expect(await texts($, '#zebra')).toEqual([])
})

test('no map in the environment gives no rows', async ($, on) => {
  map(on, { TOPIC_ID: 'kitchen' })
  expect(await texts($, '#')).toEqual([])
})

test('a map whose state.json cannot be read gives no rows', async ($, on) => {
  map(on, { KONVOLUT_HOME: '/maps/other', TOPIC_ID: 'kitchen' })
  expect(await texts($, '#')).toEqual([])
})
