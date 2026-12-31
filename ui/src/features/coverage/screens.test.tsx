// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { readViewFilter, viewFilter, type Navigate } from '../../app/navigation'
import type { CoverageSummary, Finding, FunctionPart } from '../../lib/api'
import { calls, serve } from '../../test/dom'
import { project } from '../../test/fixtures'
import { Coverage } from './Coverage'

const target = { gap: 'g9', module: 'main', function: 'hot<a, b>(int)/x', entry: 4096 }
const summary: CoverageSummary = {
  hit: 6,
  partial: 0,
  missed: 3,
  unknown: 0,
  ways: 4,
  ways_seen: 2,
  causes: { OPEN: 3 },
  gaps: 1,
  open_gaps: 1,
  to_review: 0,
  cores: { F: 'complete' },
  why: { overlay: 0, recording: 0, no_state: 0 },
  runs: [],
}
const finding: Finding = {
  id: 5,
  category: 'GENUINE_TEST_GAP',
  summary: 'No test gets here.',
  confidence: 'high',
  author: 'agent',
  review: '',
  to_review: false,
  created: 1,
  detail: {},
}
const part: FunctionPart = {
  file: 'main.cpp',
  path: '/src/main.cpp',
  own: true,
  changed: false,
  gaps: [{ id: 'g9', lines: [12], whole: false, finding }],
  lines: [
    { line: 11, text: 'if (hot) {', state: 'hit', runs: [1] },
    { line: 12, text: '  cool();', state: 'missed', gap: 'g9', cause: 'GENUINE_TEST_GAP' },
  ],
}
const withAxf = project({
  axfs: { F: { id: 1, kind: 'axf', name: 'F.axf', label: '', size: 1, sha256: 'a', added: 1, stats: null } },
})
const base = 'projects/1/coverage/F'
const answers = {
  'GET projects/1/coverage': { F: summary },
  [`GET ${base}`]: [{ ...summary, name: 'main', functions: 2 }],
  [`GET ${base}/functions`]: [{ ...summary, name: 'hot()', entry: 1 }],
  [`GET ${base}/lines`]: [part],
  [`GET ${base}/recordings`]: [],
  [`GET ${base}/gaps`]: { eligible: 0, gaps: [] },
  [`GET ${base}/gaps/places`]: { files: [], functions: [] },
  [`GET ${base}/scope`]: { total: 1, explained: 0, rejected: 0, viable: 1, left_out: {} },
}
const open = (review: boolean, initial?: string, go: Navigate = () => {}, p = withAxf) =>
  render(<Coverage project={p} review={review} job={null} version={1} go={go} initial={initial} />)

it('keeps any function name in an address, and survives a broken one', () => {
  expect(readViewFilter(viewFilter('F', target))).toEqual({ view: 'F', target })
  expect(viewFilter('F', target)).not.toContain('/')
  expect(readViewFilter('F~%5B1')).toEqual({ view: 'F' })
  expect(readViewFilter(undefined)).toEqual({ view: undefined })
})

it('opens the gap of a link even when the queue does not list it', async () => {
  serve(answers)
  open(true, viewFilter('F', target))
  expect(await screen.findByText('cool();', { exact: false })).toBeTruthy()
  expect(calls.some((c) => c.path.startsWith(base + '/lines') && c.path.includes('entry=4096'))).toBe(true)
  await userEvent.click(screen.getByRole('button', { name: 'Accept' }))
  expect(calls.at(-1)).toMatchObject({ path: 'findings/5/review', body: { accept: true } })
})

it('opens the function of a link in the source explorer', async () => {
  serve(answers)
  open(false, viewFilter('F', target))
  expect(await screen.findByText('cool();', { exact: false })).toBeTruthy()
  expect(await screen.findByRole('button', { name: 'All modules' })).toBeTruthy()
})

it('says why a function without a proven miss cannot be explained', async () => {
  const lines: FunctionPart['lines'] = [
    { line: 11, text: 'if (hot) {', state: 'hit', runs: [1] },
    { line: 12, text: '  cool();', state: 'unknown', gap: 'Did not run', cause: 'NOT_MEASURED' },
  ]
  const inlined = { ...part, file: 'power.h', path: '/src/power.h', own: false, gaps: [], lines: [lines[0]] }
  serve({ ...answers, [`GET ${base}/lines`]: [{ ...part, gaps: [], lines }, inlined] })
  open(false, viewFilter('F', target))
  expect(await screen.findByText(/^No gap to explain yet/)).toBeTruthy()
  expect(screen.getByText('unknown · Did not run')).toBeTruthy()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Explain function' }).disabled).toBe(true)
  await userEvent.click(screen.getByLabelText('Only gaps'))
  expect(screen.getByText('/src/main.cpp')).toBeTruthy()
  expect(screen.queryByText(/power\.h/)).toBeNull()
})

it('walks from a module to the source of a function', async () => {
  serve(answers)
  const user = userEvent.setup()
  open(false)
  await user.click(await screen.findByRole('button', { name: 'main · 2' }))
  await user.click(await screen.findByRole('button', { name: 'hot()' }))
  expect(await screen.findByText('cool();', { exact: false })).toBeTruthy()
})

it('points a project without an AXF to its setup', async () => {
  serve({ 'GET projects/1/coverage': { F: null } })
  const go = vi.fn<Navigate>()
  open(false, undefined, go, project())
  await userEvent.click(await screen.findByRole('button', { name: 'Project setup' }))
  expect(go).toHaveBeenCalledWith('setup', '1')
})

it('shows why the coverage cannot be read', async () => {
  serve({ 'GET projects/1/coverage': new Error('The store is locked') })
  open(false)
  expect((await screen.findByRole('alert')).textContent).toBe('The store is locked')
})

it('colors a missed line by its category and names it', async () => {
  serve(answers)
  open(false, viewFilter('F', target))
  const missed = (await screen.findByText('cool();', { exact: false })).closest('[data-cause]')
  expect(missed?.getAttribute('data-cause')).toBe('GENUINE_TEST_GAP')
  expect(missed?.textContent).toContain('Genuine test gap')
  const ran = screen.getByText('if (hot) {', { exact: false }).closest('[data-cause]')
  expect(ran?.getAttribute('data-cause')).toBe('RAN')
})

it('lets a person accept the answer of the agent or choose another category', async () => {
  serve({ ...answers, 'POST findings/5/review': null, [`POST ${base}/gaps/g9`]: { id: 6 } })
  open(false, viewFilter('F', target))
  await userEvent.click(await screen.findByRole('button', { name: 'Accept' }))
  expect(calls.at(-1)).toMatchObject({ path: 'findings/5/review', body: { accept: true } })
  expect(screen.getByRole('button', { name: 'Reject' })).toBeTruthy()
  await userEvent.click(screen.getByText('Override category'))
  await userEvent.selectOptions(screen.getByLabelText('Category'), 'DEBUG')
  await userEvent.type(screen.getByLabelText('Note'), 'Only a dump')
  await userEvent.click(screen.getByRole('button', { name: 'Save decision' }))
  expect(calls.filter((c) => c.method === 'POST').at(-1)).toEqual({
    method: 'POST',
    path: base + '/gaps/g9',
    body: { category: 'DEBUG', note: 'Only a dump' },
  })
})

it('shows the main category of a module and filters by a category of the legend', async () => {
  const mixed = { ...summary, missed: 4, causes: { GENUINE_TEST_GAP: 3, BACKGROUND_IDLE: 1 } }
  serve({
    ...answers,
    'GET projects/1/coverage': { F: mixed },
    [`GET ${base}`]: [{ ...mixed, name: 'main', functions: 2 }],
  })
  const user = userEvent.setup()
  open(false)
  const row = (await screen.findByRole('button', { name: 'main · 2' })).closest('tr')!
  expect(row.dataset.cause).toBe('GENUINE_TEST_GAP')
  expect(within(row).getByText('Genuine test gap').textContent).toContain('75.0%')
  expect(within(row).getByRole('img').getAttribute('aria-label')).toContain(
    'Background / idle code 10.0%, 1 of 10 lines',
  )

  await user.click(screen.getByRole('button', { name: /^Background \/ idle code/ }))
  expect(calls.some((c) => c.path.includes('cause=BACKGROUND_IDLE'))).toBe(true)
  await user.click(await screen.findByRole('button', { name: 'Clear filter' }))
  expect(screen.queryByRole('button', { name: 'Clear filter' })).toBeNull()
})

it('lists the categories of the project settings, also those without lines', async () => {
  serve(answers)
  const p = structuredClone(withAxf)
  p.settings.triage.allowed = ['BACKGROUND_IDLE']
  open(false, undefined, undefined, p)
  const legend = (await screen.findAllByRole('list')).find((l) => l.className === 'legend')!
  expect(within(legend).getByText('Background / idle code')).toBeTruthy()
  expect(within(legend).queryByText('Fault-injection-required')).toBeNull()
})

it('sorts modules by a column header, and keeps the order for the functions', async () => {
  const row = (name: string, missed: number) => ({ ...summary, name, missed, functions: 2 })
  serve({
    ...answers,
    [`GET ${base}`]: [row('Alpha', 2), row('Beta', 30), row('Gamma', 4)],
    [`GET ${base}/functions`]: [
      { ...summary, name: 'small()', missed: 1, entry: 1 },
      { ...summary, name: 'large()', missed: 9, entry: 2 },
    ],
  })
  const user = userEvent.setup()
  open(false)
  await screen.findByRole('button', { name: 'Alpha · 2' })
  const names = () =>
    screen
      .getAllByRole('row')
      .slice(1)
      .map((r) => within(r).getByRole('button').textContent?.split(' ')[0])
  const missed = () => screen.getByRole('columnheader', { name: 'Missed' })
  const click = () => user.click(within(missed()).getByRole('button'))
  await click()
  expect(names()).toEqual(['Beta', 'Gamma', 'Alpha'])
  expect(missed().getAttribute('aria-sort')).toBe('descending')
  await click()
  expect(names()).toEqual(['Alpha', 'Gamma', 'Beta'])
  await click()
  expect(names()).toEqual(['Alpha', 'Beta', 'Gamma'])
  expect(missed().getAttribute('aria-sort')).toBeNull()

  await click()
  await user.click(screen.getByRole('button', { name: 'Beta · 2' }))
  await screen.findByRole('button', { name: 'large()' })
  expect(names()).toEqual(['large()', 'small()'])
})

it('finds gaps by a function or file from a list', async () => {
  const at = (entry: number) => ({ module: 'main', function: 'hot(int)', entry, gaps: 2 })
  serve({
    ...answers,
    [`GET ${base}/gaps/places`]: {
      files: [{ file: 'D:/fw/a&b/main.cpp', gaps: 3 }],
      functions: [at(4096), at(8192), { ...at(1), module: 'other', gaps: 1 }],
    },
  })
  const user = userEvent.setup()
  open(true)
  const kind = await screen.findByLabelText('Find gaps by')
  await vi.waitFor(() => expect(kind.hasAttribute('disabled')).toBe(false))
  await user.selectOptions(kind, 'By function')
  // Two functions of a module can share a name.
  await user.selectOptions(screen.getByLabelText('Function'), 'hot(int) · 0x2000 · 2 gaps')
  expect(screen.getByRole('option', { name: 'hot(int) · 1 gap' }).closest('optgroup')?.label).toBe('other')
  const asked = () => new URLSearchParams(calls.at(-1)?.path.split('?')[1])
  expect([asked().get('module'), asked().get('function'), asked().get('entry')]).toEqual([
    'main',
    'hot(int)',
    '8192',
  ])
  await user.selectOptions(kind, 'By file')
  expect(asked().has('function')).toBe(false)
  await user.selectOptions(screen.getByLabelText('File'), 'main.cpp · 3 gaps')
  expect(asked().get('file')).toBe('D:/fw/a&b/main.cpp')
})

it('says why there are no gaps without a complete recording', async () => {
  serve({
    ...answers,
    'GET projects/1/coverage': { F: { ...summary, gaps: 0, open_gaps: 0, missed: 0, unknown: 3 } },
  })
  open(true)
  expect(await screen.findByText(/^No gaps yet/)).toBeTruthy()
  expect(screen.getByLabelText('Find gaps by').hasAttribute('disabled')).toBe(true)
})

it('asks for a test only when the reason was accepted', async () => {
  const go = vi.fn<Navigate>()
  const accepted = { ...finding, review: 'accepted' as const }
  const known = { ...part, gaps: [{ ...part.gaps[0], finding: accepted }] }
  serve({ ...answers, [`GET ${base}/lines`]: [part] })
  const view = open(true, viewFilter('F', target), go)
  expect(await screen.findByRole('button', { name: 'Accept' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Propose a test' })).toBeNull()
  view.unmount()
  serve({ ...answers, [`GET ${base}/lines`]: [known] })
  open(true, viewFilter('F', target), go)
  await userEvent.click(await screen.findByRole('button', { name: 'Propose a test' }))
  expect(calls.at(-1)).toMatchObject({ path: 'projects/1/tests', body: { view: 'F', gap: 'g9' } })
  expect(go).toHaveBeenCalledWith('tests')
})

const recording = (run_id: number, name: string) => ({
  id: run_id + 50,
  run_id,
  name,
  core: 'F',
  added: 1,
  complete: true,
  hits: 1,
  new: 1,
  new_ways: 0,
  only: 0,
  adds: true,
})

it('explains viable gaps of all recordings or of one run', async () => {
  const left_out = { follows: 1200, no_source: 4 }
  serve({
    ...answers,
    'GET projects/1/coverage': { F: { ...summary, runs: [recording(8, 'erase'), recording(7, 'read')] } },
    [`GET ${base}/scope`]: { total: 1300, explained: 6, rejected: 0, viable: 90, left_out },
  })
  const user = userEvent.setup()
  open(true)
  expect(await screen.findByText('90 of 1,294 open gaps')).toBeTruthy()
  await user.click(screen.getByText('Why 1,204 are left out'))
  expect(screen.getByRole('cell', { name: 'Follows from another gap' })).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Explain 10 gaps' }))
  expect(calls.at(-1)).toMatchObject({ path: base + '/explain', body: { limit: 10 } })
  expect(calls.at(-1)?.body).not.toHaveProperty('run')

  await user.selectOptions(screen.getByLabelText('Triage scope'), 'Run #7 · read')
  expect(await screen.findByRole('option', { name: 'All gaps next to run #7' })).toBeTruthy()
  await vi.waitFor(() => expect(calls.some((c) => /gaps\?.*viable=true&run=7/.test(c.path))).toBe(true))
  await user.click(await screen.findByRole('button', { name: 'Explain 10 gaps' }))
  expect(calls.at(-1)?.body).toEqual({ limit: 10, run: 7 })
})

it('explains every gap of a place that a person chose', async () => {
  serve({
    ...answers,
    [`GET ${base}/gaps/places`]: {
      files: [{ file: 'main.cpp', gaps: 2 }],
      functions: [{ module: 'main', function: 'hot()', entry: 4096, gaps: 2 }],
    },
    [`GET ${base}/gaps`]: { eligible: 2, gaps: [] },
    [`GET ${base}/functions`]: [{ ...summary, name: 'hot()', entry: 1, open_gaps: 5 }],
  })
  const user = userEvent.setup()
  const queue = open(true)
  const kind = await screen.findByLabelText('Find gaps by')
  await vi.waitFor(() => expect(kind.hasAttribute('disabled')).toBe(false))
  await user.selectOptions(kind, 'By file')
  await user.selectOptions(screen.getByLabelText('File'), 'main.cpp · 2 gaps')
  await user.click(await screen.findByRole('button', { name: 'Explain 2 gaps of this file' }))
  expect(calls.at(-1)?.body).toEqual({ file: 'main.cpp', limit: 200 })
  queue.unmount()

  open(false)
  await user.click(await screen.findByRole('button', { name: 'main · 2' }))
  await user.click(await screen.findByRole('button', { name: 'Explain 5 gaps of this module' }))
  expect(calls.at(-1)?.body).toEqual({ module: 'main', limit: 200 })
})
