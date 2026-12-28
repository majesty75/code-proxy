// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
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
  category: 'HOST_TEST_GAP',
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
    { line: 12, text: '  cool();', state: 'missed', gap: 'g9' },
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
