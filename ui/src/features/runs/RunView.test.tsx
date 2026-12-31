// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import type { Navigate } from '../../app/navigation'
import type { EvidenceRow, Job, Result, Run, RunEvent, Sample } from '../../lib/api'
import { calls, serve } from '../../test/dom'
import { event, receipt, run, STEPS } from '../../test/fixtures'
import { RunView } from './RunView'

const row = (values: Partial<EvidenceRow>): EvidenceRow => ({
  id: 'R1',
  kind: 'reached',
  gap: 'abc',
  module: 'main',
  function: 'replay(int)',
  entry: 4096,
  file: 'D:\\build\\src\\main.cpp',
  lines: [7, 8],
  category: 'FAULT_INJECTION',
  importance: 90,
  confidence: 'high',
  to_review: false,
  text: '2 of 2 missed lines ran for the first time.',
  closed: true,
  ...values,
})
const result: Result = {
  verdict: 'accept',
  records: 5000,
  trace: { flow_errors: 0, fifo_overflows: 0 },
  test: { ended: 'finished', exit_code: 0, passed: 4, failed: 0 },
  coverage: { id: 1, hits: 60, new: 10, before: 50, after: 60, total: 100 },
  closures: { closed: 1, partly: 0, critical: 1, contradicted: 0 },
  gaps: {
    total: 3,
    unexplained: 1,
    to_review: 0,
    categories: [
      { category: 'GENUINE_TEST_GAP', gaps: 2, lines: 9, importance: 77 },
      { category: 'OPEN', gaps: 1, lines: 2, importance: null },
    ],
  },
  summary: {
    outcome: 'Coverage merged.',
    change: '60 lines reached.',
    risk: 'Calculated risk.',
    next: 'Calculated next step.',
    evidence: [
      row({}),
      row({ id: 'G1', kind: 'open', gap: 'def', function: 'flush()', category: 'OPEN', importance: null }),
    ],
  },
  agents: {
    triage: receipt({ input: 1000, output: 200, cached: 400, attempts: 2, reported: 2 }),
    summary: receipt(),
  },
  usage: receipt({ input: 1100, output: 220, cached: 440, attempts: 3, reported: 3 }),
  triage: { state: 'done', message: '', done: 2, total: 2 },
}
const go = vi.fn<Navigate>()

function open(r: Run, more: { events?: RunEvent[]; samples?: Sample[]; job?: Job } = {}) {
  render(
    <RunView
      run={r}
      steps={STEPS}
      events={more.events ?? []}
      samples={more.samples ?? []}
      go={go}
      job={more.job ?? null}
      coverage="projects/1/coverage/F"
      limit={10}
      version={1}
      busy={more.job?.state === 'running'}
      reviewed={3}
      baseline={{ manual: 30, assisted: 10, stages: {} }}
      rates={{ currency: 'USD', input: 2, cached: 1, output: 10 }}
    />,
  )
  return { user: userEvent.setup(), tab: (name: string) => screen.getByRole('button', { name }) }
}

it('shows the calculated summary with its evidence, and why there is no other text', async () => {
  const { user, tab } = open(run({ result: { ...result, narrative_note: 'OpenCode was not found' } }))
  await user.click(tab('Summary'))
  expect(screen.getByText('Calculated summary')).toBeTruthy()
  expect(screen.getByText(/OpenCode was not found/)).toBeTruthy()
  expect(screen.getByText('50.0% → 60.0%')).toBeTruthy()
  expect(screen.getByText('77 / 100')).toBeTruthy()
  expect(screen.getByText('Not rated')).toBeTruthy()
  expect(screen.getAllByText('main.cpp, lines 7 to 8')).toHaveLength(2)

  const links = screen.getAllByRole('button', { name: 'Open evidence' })
  await user.click(links[0])
  expect(go).toHaveBeenLastCalledWith('coverage', expect.stringMatching(/^F~.*abc/))
  await user.click(links[1])
  expect(go).toHaveBeenLastCalledWith('review', expect.stringMatching(/^F~.*def/))
})

it('prefers the words of the summary agent and keeps the calculated numbers next to them', async () => {
  const narrative = {
    headline: 'Replay ran.',
    findings: [{ evidence: 'R1', text: 'It rebuilds the map.' }],
    risk: 'Flush is untested.',
    next: 'Fill the cache.',
    model: 'lab/model',
  }
  const { user, tab } = open(run({ result: { ...result, narrative, narrative_note: '' } }))
  await user.click(tab('Summary'))
  expect(screen.getByText('Replay ran.')).toBeTruthy()
  expect(screen.getByText('It rebuilds the map.')).toBeTruthy()
  expect(screen.getByText('2 of 2 missed lines ran for the first time.', { selector: 'small' })).toBeTruthy()
  expect(screen.getByText('60 lines reached.')).toBeTruthy()
  expect(screen.queryByText('Calculated risk.', { exact: false })).toBeNull()
  expect(screen.getByText(/lab\/model/)).toBeTruthy()
})

it('lists the tokens per agent and per gap, with their cost', async () => {
  const { user, tab } = open(run({ result }))
  await user.click(tab('Usage & effort'))
  expect(screen.getByText('600')).toBeTruthy() // 1,200 triage tokens for 2 gaps.
  const triage = screen.getByRole('cell', { name: 'Triage agent' }).closest('tr')!
  expect(within(triage).getByText('1,200')).toBeTruthy()
  // 600 new at 2, 400 cached at 1 and 200 output at 10, per million.
  expect(within(triage).getByText('$0.0036')).toBeTruthy()
  expect(screen.getByText('1.00 h')).toBeTruthy()
  expect(screen.getByText(/Only totals are measured/)).toBeTruthy()
})

it('follows the throughput and the test bench while it records', async () => {
  const samples = [0, 2, 4].map((t) => ({ t, records: t * 1000, passed: t, failed: 0 }))
  const events = [event(1, { step: 'record', kind: 'start', node: '', text: '' })]
  const { user, tab } = open(run({ status: 'running', finished: null, result: {} }), { events, samples })
  await user.click(tab('Trace monitor'))
  expect(screen.getByText('1K/s')).toBeTruthy()
  expect(screen.getByText('Live')).toBeTruthy()
  expect(screen.getByText('Testing')).toBeTruthy()
  expect(screen.getByText('BOARD1')).toBeTruthy()
  expect(screen.getByRole('img', { name: /Trace records per second over 4 s/ })).toBeTruthy()
})

it('says what is unknown for a run of an older version', async () => {
  const old: Result = { summary: { outcome: 'Done.', change: 'c', risk: 'r', next: 'n' }, usage: receipt() }
  const { user, tab } = open(run({ result: old }))
  await user.click(tab('Trace monitor'))
  expect(screen.getByText('This run has no throughput samples.')).toBeTruthy()
  await user.click(tab('Summary'))
  expect(screen.getByText('This run has no comparison.')).toBeTruthy()
  expect(screen.getByText('This run has no gap breakdown.')).toBeTruthy()
  await user.click(tab('Usage & effort'))
  expect(
    within(screen.getByRole('cell', { name: 'Triage agent' }).closest('tr')!).getByText('120'),
  ).toBeTruthy()
})

it('gives the event rows no class that the page styles for something else', async () => {
  const { user, tab } = open(run(), { events: [event(1), event(2, { kind: 'done', text: '' })] })
  await user.click(tab('Console'))
  const rows = document.querySelectorAll('.event-log > div')
  expect([...rows].map((r) => r.className)).toEqual(['', ''])
  await user.type(screen.getByLabelText('Search events'), 'nothing like this')
  expect(screen.getByText('No matching events')).toBeTruthy()
})

it('shows the tokens of each agent on the graph', () => {
  open(run({ result }))
  expect(within(screen.getByRole('button', { name: /Triage agent/ })).getByText('1,200 tokens')).toBeTruthy()
  expect(within(screen.getByRole('button', { name: /Summary agent/ })).getByText('120 tokens')).toBeTruthy()
  expect(within(screen.getByRole('button', { name: /Coverage agent/ })).getByText('0 tokens')).toBeTruthy()
})

it('asks before it stops an export and reports a refused stop', async () => {
  serve({ 'POST runs/7/stop': new Error('This run is not active') })
  const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true)
  const events = [event(1, { step: 'export', kind: 'start' })]
  const { user, tab } = open(run({ status: 'running', finished: null }), { events })
  await user.click(tab('Stop run'))
  expect(calls).toEqual([])
  await user.click(tab('Stop run'))
  expect(ask).toHaveBeenCalledTimes(2)
  expect((await screen.findByRole('alert')).textContent).toBe('This run is not active')
})

it('lists the saved files and the inputs of the run', async () => {
  serve({})
  const { user, tab } = open(
    run({ result: { folder: '/runs/7', files: [{ name: 'results.xml', size: 2048 }] } }),
  )
  await user.click(tab('Artifacts'))
  expect(screen.getByText('results.xml')).toBeTruthy()
  expect(screen.getByText('2.0 KB')).toBeTruthy()
  await user.click(tab('Open folder'))
  expect(calls[0]).toMatchObject({ method: 'POST', path: 'runs/7/open' })
})

it('says when TRACE32 is blocked, by what and for how long', () => {
  const since = Date.now() / 1000 - 72
  const text = 'TRACE32: debug port fail'
  const powerview = { state: 'dialog' as const, doing: 'COVerage.ADD', since, text, output: 'attached' }
  open(run({ status: 'running', finished: null, result: { powerview } }))
  expect(screen.getByRole('status').textContent).toBe('TRACE32 · Blocked by a message')
  expect(screen.getByText(text)).toBeTruthy()
  expect(screen.getByText('attached')).toBeTruthy()
  expect(screen.getByText(/1 min 1\d s/)).toBeTruthy()
})

it('says nothing about TRACE32 while it answers, and after the run', () => {
  open(run({ status: 'running', finished: null, result: { powerview: { state: 'ready' } } }))
  open(run({ result: { powerview: { state: 'stuck', doing: 'Break' } } }))
  expect(screen.queryByText(/TRACE32 ·/)).toBeNull()
})

it('confirms a stop, and asks first when it would lose the recording', async () => {
  serve({})
  const asked = vi.spyOn(window, 'confirm').mockReturnValue(false)
  const recording = [event(1, { step: 'record', kind: 'start' })]
  const r = run({ status: 'running', finished: null })
  const { user, tab } = open(r, { events: recording })
  await user.click(tab('Stop recording'))
  expect(await screen.findByText(/Stopping…/)).toBeTruthy()
  expect(asked).not.toHaveBeenCalled()

  open(
    { ...r, result: { test: { ended: 'stopped', exit_code: null, passed: 1, failed: 0 } } },
    { events: recording },
  )
  await user.click(tab('Stop run'))
  expect(asked).toHaveBeenCalledOnce()
  asked.mockRestore()
})

const scope = { total: 9, explained: 1, rejected: 0, viable: 3, left_out: { elsewhere: 2, follows: 3 } }

it('explains the gaps next to what one run executed', async () => {
  serve({ 'GET projects/1/coverage/F/scope': scope })
  const { user } = open(run({ result }))
  expect(await screen.findByText('3 of 8 open gaps')).toBeTruthy()
  expect(calls[0].path).toBe('projects/1/coverage/F/scope?run=7')
  await user.click(screen.getByText('Why 5 are left out'))
  expect(screen.getByRole('cell', { name: 'Not next to this run' })).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Explain 3 gaps' }))
  expect(calls.at(-1)).toMatchObject({ path: 'projects/1/coverage/F/explain', body: { run: 7, limit: 10 } })
})

const gap = (id: string, values: Partial<Job['gaps'][number]>): Job['gaps'][number] => ({
  id,
  module: 'main',
  function: id + '(int)',
  lines: 2,
  state: 'waiting',
  text: '',
  doing: '',
  steps: 0,
  ...values,
})
const triaging = (gaps: Job['gaps'], values: Partial<Job> = {}): Job => ({
  usage: receipt(),
  run_id: 7,
  id: 1,
  project_id: 1,
  view: 'F',
  state: 'running',
  message: '',
  gaps,
  ...values,
})

it('shows the reasoning about the gaps that are explained at the same time', async () => {
  serve({
    'GET projects/1/coverage/F/scope': scope,
    'GET explain/gaps/hot': [
      { at: 1, kind: 'thought', text: 'Who calls it?' },
      { at: 2, kind: 'tool', text: 'grep', arguments: '{"pattern": "hot"}', answer: '{"hits": 3}' },
    ],
    'GET explain/gaps/cold': [{ at: 1, kind: 'thought', text: 'The flag is never set.' }],
  })
  const { user } = open(run({ result }), {
    job: triaging([
      gap('done', { state: 'done', steps: 4 }),
      gap('hot', { state: 'running', doing: 'Reading the gap', steps: 2 }),
      gap('cold', { state: 'running', doing: 'Searching for flag', steps: 1 }),
      gap('later', {}),
    ]),
  })
  expect(screen.getByText(/2 gaps at the same time/, { selector: 'p' })).toBeTruthy()
  expect(await screen.findByText('Who calls it?')).toBeTruthy() // The first one at work.
  await user.click(screen.getByText('grep'))
  expect(screen.getByLabelText('Answer').textContent).toBe('{"hits": 3}')
  await user.click(screen.getByRole('button', { name: /cold\(int\)/ }))
  expect(await screen.findByText('The flag is never set.')).toBeTruthy()
  expect(screen.queryByText('Who calls it?')).toBeNull()
  await user.click(screen.getByRole('button', { name: /later\(int\)/ }))
  expect(screen.getByText('The agent has not started on this gap')).toBeTruthy()
})

it('says when a model sends no reasoning', async () => {
  serve({
    'GET projects/1/coverage/F/scope': scope,
    'GET explain/gaps/hot': [{ at: 2, kind: 'tool', text: 'get_gap', arguments: '', answer: '{}' }],
  })
  open(run({ result }), { job: triaging([gap('hot', { state: 'done', steps: 1 })], { state: 'done' }) })
  expect(await screen.findByText(/sent no reasoning/)).toBeTruthy()
})

it('shows an imported run with only its coverage', async () => {
  serve({ 'GET projects/1/coverage/F/scope': scope })
  const inputs = { core: 'F', command: 'Night test', imported: true, file: 'fcore.xml' }
  const events = [event(1, { step: 'coverage', kind: 'start' }), event(2, { step: 'coverage', kind: 'done' })]
  const { user, tab } = open(run({ inputs, result: { coverage: result.coverage, verdict: 'accept' } }), {
    events,
  })
  expect(screen.getByText('Imported')).toBeTruthy()
  const phases = within(screen.getByRole('list', { name: 'Progress' })).getAllByRole('listitem')
  expect(phases.filter((p) => p.textContent?.includes('Skipped'))).toHaveLength(phases.length - 1)
  expect(screen.queryByRole('button', { name: 'Trace monitor' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Use again' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Delete run' })).toBeTruthy()
  await user.click(tab('Artifacts'))
  expect(screen.getByText('fcore.xml')).toBeTruthy()
})

it('keeps the triage step at work after the run has ended', () => {
  const job = triaging([gap('hot', { state: 'running', doing: 'Reading the gap' })])
  open(run({ result }), { job, events: [event(1, { step: 'triage', kind: 'start' })] })
  expect(screen.getByText('Triage · F · run #7')).toBeTruthy()
  const phase = within(screen.getByRole('list', { name: 'Progress' })).getByText('Triage')
  expect(phase.closest('li')?.className).toBe('active')
})
