// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import type { Navigate } from '../../app/navigation'
import type { Targets, TestCase, TestJob, TestProposal } from '../../lib/api'
import { calls, serve } from '../../test/dom'
import { project, receipt, settings } from '../../test/fixtures'
import { coresOf, nextStep, proposalFor, status } from './proposals'
import { ProposedRun } from './ProposedRun'
import { TestWriter } from './TestWriter'

const proposal = (values: Partial<TestProposal> = {}): TestProposal => ({
  id: 3,
  view: 'F',
  gap: 'g9',
  target: { module: 'main', function: 'hot(int)', entry: 4096, file: 'C:\\fw\\main.cpp', lines: [7, 8] },
  kind: 'command',
  command: './Tester -i WB?SIZE=4',
  state: 'proposed',
  decided_by: '',
  created: 1,
  detail: {
    why: 'It sends a size above 3.',
    needs: '',
    warnings: ['The test does not seem to read SIZE'],
    evidence: [{ claim: 'It sends SIZE', type: 'test', ref: 'tests.cpp:8' }],
    reason: { category: 'GENUINE_TEST_GAP', summary: 'No test sends more than 3.' },
    loop: null,
  },
  recordings: [],
  result: '',
  ...values,
})
const recording: TestProposal['recordings'][number] = {
  id: 21,
  outcome: 'missed',
  reached: [],
  test_failed: false,
}
const job: TestJob = {
  id: 1,
  project_id: 1,
  view: 'F',
  gap: 'g9',
  state: 'running',
  message: '',
  doing: 'Looking for tests: write',
  loop: null,
  usage: receipt(),
}
const path = 'projects/1/tests'
const ready = project({
  tester_root: '/tester',
  settings: settings({ tests: { macro: 'ADD', minutes: 20, tries: 3 } }),
})
const posts = () => calls.filter((c) => c.method === 'POST')
function open(rows: TestProposal[], values: Partial<Parameters<typeof TestWriter>[0]> = {}) {
  serve({ ['GET ' + path]: rows })
  const go = vi.fn<Navigate>()
  render(<TestWriter project={ready} job={null} problem="" version={1} go={go} initial="3" {...values} />)
  return go
}
const target: Targets['rows'][number] = {
  ...proposal().target,
  gap: 'g9',
  view: 'F',
  area: 'high',
  category: 'FAULT_INJECTION',
  summary: 'Only a failed read gets here.',
  importance: 83,
}

it('says what a proposal waits for', () => {
  const approved = { state: 'approved' } as const
  expect(status(proposal()).text).toBe('To review')
  expect(status(proposal(approved)).text).toBe('To record')
  expect(status(proposal({ ...approved, result: 'confirmed' })).text).toBe('Reached twice')
  expect(status(proposal({ kind: 'tester_feature' })).text).toBe('Needs a tester feature')
  expect(nextStep(proposal({ ...approved, result: 'reached' }))).toContain('once more')
  expect(nextStep(proposal({ state: 'rejected' }))).toBe('')
})

it('finds the cores of a view, and the proposal of a gap that has another ID now', () => {
  const shared = settings({ cores: { H0: ready.settings.cores.F, H1: ready.settings.cores.F } })
  expect(coresOf({ ...shared, images: { H0: 'H', H1: 'H' } }, 'H')).toEqual(['H0', 'H1'])
  expect(coresOf(ready.settings, 'F')).toEqual(['F'])
  const gap = { module: 'main', function: 'hot(int)', entry: 4096 }
  expect(proposalFor([proposal()], { ...gap, lines: [8] })?.id).toBe(3)
  expect(proposalFor([proposal()], { ...gap, lines: [12] })).toBeUndefined()
})

it('lets a person correct and approve a command', async () => {
  const go = open([proposal()])
  const user = userEvent.setup()
  const command = await screen.findByLabelText('Test command')
  expect(screen.getByText('The test does not seem to read SIZE.')).toBeTruthy()
  expect(screen.getByText('Lines 7, 8 of main.cpp')).toBeTruthy()
  await user.type(command, '0')
  await user.click(screen.getByRole('button', { name: 'Approve' }))
  expect(posts()).toEqual([
    { method: 'POST', path: path + '/3', body: { state: 'approved', command: './Tester -i WB?SIZE=40' } },
  ])
  await user.click(screen.getByRole('button', { name: 'Open gap' }))
  expect(go).toHaveBeenCalledWith('review', expect.stringMatching(/^F~.*g9/))
})

it('leads from an approved command to the recording, and from a miss to another test', async () => {
  const missed = proposal({ id: 4, state: 'approved', result: 'missed', recordings: [recording] })
  const go = open([proposal({ state: 'approved' }), missed])
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Fill in test run' }))
  expect(go).toHaveBeenLastCalledWith('new', 't3')
  expect(screen.getByLabelText<HTMLInputElement>('Test command').readOnly).toBe(true)
  await user.click(screen.getByRole('button', { name: /#4/ }))
  expect(screen.getByRole('cell', { name: '0 of 2' })).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Run #21' }))
  expect(go).toHaveBeenLastCalledWith(21)
  await user.click(screen.getByRole('button', { name: 'Propose another test' }))
  expect(posts().at(-1)).toEqual({ method: 'POST', path, body: { view: 'F', gap: 'g9' } })
})

it('filters the list, and shows what is missing in the tester', async () => {
  const feature = proposal({ id: 5, kind: 'tester_feature', command: '' })
  feature.detail = { ...feature.detail, needs: 'A read error of the NAND' }
  open([proposal(), feature], { initial: '5' })
  expect(await screen.findByRole('heading', { name: 'What is missing' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
  expect(screen.queryByLabelText('Test command')).toBeNull()
  const user = userEvent.setup()
  await user.selectOptions(screen.getByLabelText('Show proposals'), 'review')
  expect(screen.queryByText('A read error of the NAND')).toBeNull()
  await user.selectOptions(screen.getByLabelText('Show proposals'), 'reached')
  expect(screen.getByText('No proposals in this selection.')).toBeTruthy()
})

it('shows the agent at work and stops it', async () => {
  open([], { job })
  expect(screen.getByRole('status').textContent).toContain('Looking for tests: write')
  await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
  expect(posts()[0].path).toBe(path + '/stop')
  expect(await screen.findByText(/^No proposals yet/)).toBeTruthy()
})

it('lists the most important gaps first, and proposes a test for one', async () => {
  const go = open([], { initial: undefined })
  serve({
    ['GET ' + path]: [],
    [`GET ${path}/targets`]: { total: 1, to_review: 2, rows: [target] } satisfies Targets,
    ['POST ' + path]: null,
  })
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'Proposals' }))
  await user.click(screen.getByRole('button', { name: 'Next targets' }))
  const row = (await screen.findByRole('button', { name: 'hot(int)' })).closest('tr')!
  expect(row.textContent).toContain('Fault-injection-required')
  expect(within(row).getByText('83')).toBeTruthy()
  expect(within(row).getByText('Important')).toBeTruthy()
  expect(screen.getByText(/^2 more gaps could get a test/)).toBeTruthy()
  await user.click(within(row).getByRole('button', { name: 'hot(int)' }))
  expect(go).toHaveBeenCalledWith('review', expect.stringMatching(/^F~.*g9/))
  await user.click(within(row).getByRole('button', { name: 'Propose a test' }))
  expect(posts()).toEqual([{ method: 'POST', path, body: { view: 'F', gap: 'g9' } }])
})

it('starts a loop only after saying what it records', async () => {
  open([], { initial: undefined })
  serve({
    ['GET ' + path]: [],
    [`GET ${path}/targets`]: { total: 1, to_review: 0, rows: [target] } satisfies Targets,
    [`POST ${path}/loop`]: null,
  })
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'Proposals' }))
  await user.click(screen.getByRole('button', { name: 'Next targets' }))
  await user.click(await screen.findByRole('button', { name: 'Start loop' }))
  const dialog = screen.getByRole('dialog', { name: 'Start test loop' })
  expect(dialog.textContent).toContain('without a review')
  expect(dialog.textContent).toContain('At most 3, with earlier ones')
  expect(posts()).toEqual([])
  await user.click(within(dialog).getByRole('button', { name: 'Start loop' }))
  expect(posts()).toEqual([
    { method: 'POST', path: path + '/loop', body: { view: 'F', gap: 'g9', core: 'F' } },
  ])
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('shows each try of a loop with its recording, and how the loop ended', async () => {
  const mine = { ...proposal().detail, loop: 1 }
  const approved = { state: 'approved', decided_by: 'loop', detail: mine } as const
  const first = proposal({ id: 4, ...approved, command: 'one', result: 'missed', recordings: [recording] })
  const second = proposal({ id: 5, ...approved, command: 'two', result: 'reached' })
  second.recordings = [{ ...recording, id: 22, outcome: 'reached', reached: [7, 8] }]
  const loop = { try: 2, tries: 3, run: 22, filled: true }
  const ended = { ...job, state: 'done' as const, message: 'The gap is closed.', loop }
  const go = open([second, first, proposal()], { job: ended, initial: undefined })
  const panel = (await screen.findByText('Test loop · try 2 of 3')).closest('section')!
  const rows = await within(panel).findAllByRole('row')
  expect(rows.slice(1).map((r) => r.textContent)).toEqual([
    '1oneRun #21Not reached0 of 2',
    '2twoRun #22Reached once2 of 2',
  ])
  expect(within(panel).getByText('Gap closed')).toBeTruthy()
  const user = userEvent.setup()
  await user.click(within(panel).getByRole('button', { name: 'Run #22' }))
  expect(go).toHaveBeenLastCalledWith(22)
  await user.click(within(panel).getByRole('button', { name: 'one' }))
  expect(await screen.findByText(/#4 · Existing test · Approved by the loop/)).toBeTruthy()
})

it('leads to the review while no gap can get a test', async () => {
  const go = open([], { initial: undefined })
  serve({ ['GET ' + path]: [], [`GET ${path}/targets`]: { total: 0, to_review: 1, rows: [] } })
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'Proposals' }))
  await user.click(screen.getByRole('button', { name: 'Next targets' }))
  const empty = (await screen.findByText(/^1 more gap could get a test/)).closest('div')!
  await user.click(within(empty).getByRole('button', { name: 'Gap review' }))
  expect(go).toHaveBeenCalledWith('review')
})

it('asks for the macro first', async () => {
  const go = open([], { project: project({ tester_root: '/tester' }), initial: undefined })
  await userEvent.click(await screen.findByRole('button', { name: 'Project setup' }))
  expect(go).toHaveBeenCalledWith('setup', '4')
})

it('lists and searches the tests that exist', async () => {
  const test: TestCase = {
    name: 'WriteBig',
    short: 'WB',
    category: 'Writes',
    registered: 'tests.h:3',
    file: 'tests.cpp',
    line: 6,
    parameters: ['SIZE', 'LUN'],
    parameters_complete: true,
  }
  const lost = { name: 'Lost', short: '', file: '', parameters: [], parameters_complete: false }
  open([])
  serve({ ['GET ' + path]: [], [`GET ${path}/list`]: [test, { ...test, ...lost }] })
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'Existing tests' }))
  const row = (await screen.findByText('WriteBig')).closest('tr')!
  expect(within(row).getByText('SIZE, LUN')).toBeTruthy()
  expect(screen.getByText('Function not found')).toBeTruthy()
  await user.type(screen.getByLabelText('Search tests'), 'write lun')
  expect(screen.queryByText('Lost')).toBeNull()
  expect(screen.getByText('1 test')).toBeTruthy()
})

it('fills in a run only from an approved proposal', async () => {
  const props = { id: 3, project: ready, demo: true, go: vi.fn<Navigate>(), refresh: async () => {} }
  serve({ ['GET ' + path]: [proposal()] })
  const view = render(<ProposedRun {...props} />)
  expect(await screen.findByText(/is not approved/)).toBeTruthy()
  view.unmount()
  serve({ ['GET ' + path]: [proposal({ state: 'approved' })], 'POST projects/1/runs': { id: 9 } })
  render(<ProposedRun {...props} />)
  expect((await screen.findByLabelText<HTMLInputElement>('Test command')).readOnly).toBe(true)
  await userEvent.click(screen.getByRole('button', { name: 'Start simulation' }))
  expect(posts().at(-1)?.body).toMatchObject({ core: 'F', command: './Tester -i WB?SIZE=4', proposal: 3 })
  expect(props.go).toHaveBeenCalledWith(9)
})
