// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import type { Navigate } from '../../app/navigation'
import type { Checks, Insights } from '../../lib/api'
import { calls, serve } from '../../test/dom'
import { insights, project, receipt, run, settings } from '../../test/fixtures'
import { Impact } from './Impact'
import { Overview } from './Overview'
import { readable } from './SoftwareChecks'

const refresh = async () => {}
const show = (data: Insights, p = project()) =>
  render(<Impact project={p} data={data} refresh={refresh} agentProblem="" />)
const tile = (name: string) => screen.getByText(name).closest('.metric')!.textContent

it('shows a dash for every figure that was not measured', () => {
  show(insights())
  for (const name of ['Est. effort saved', 'Clean captures', 'Time to diagnosis', 'Repeatability'])
    expect(tile(name)).toContain('—')
  expect(tile('Cost per reviewed gap')).toContain('—')
})

it('names the counts behind every figure', () => {
  const base = insights()
  show(
    insights({
      quality: { ...base.quality, reviewed: 6 },
      agents: { triage: receipt() },
      operations: {
        captures: { clean: 3, attempts: 4 },
        closures: { closed: 5, verified: 2, critical: 1 },
        board: { lines: 90, hours: 1.5, runs: 3 },
        repeat: { confirmed: 1, reached: 4 },
        exclusions: { contradicted: 1, decided: 2 },
        diagnosis: { median_minutes: 90, runs: 3 },
        cost: { currency: 'USD', total: 3, per_gap: 0.5, partial: true },
      },
    }),
    project({ settings: settings({ baseline: { manual: 40, assisted: 10, stages: {} } }) }),
  )
  expect(tile('Est. effort saved')).toContain('3.0 h')
  expect(tile('Clean captures')).toContain('75.0%3 of 4 attempts')
  expect(tile('Gaps closed by runs')).toContain('2 with passing test checks')
  expect(tile('Time to diagnosis')).toContain('1 h 30 min')
  expect(tile('Cost per reviewed gap')).toContain('≥ $0.50')
  expect(tile('New lines per board hour')).toContain('60')
  expect(tile('False exclusions')).toContain('50.0%')
})

it('adds up the stage times only when all of them are entered', async () => {
  serve({ 'PUT projects/1/settings': null })
  const user = userEvent.setup()
  show(insights())
  const stages = ['Collect evidence', 'Investigate the cause', 'Review the answer', 'Correct and repeat']
  for (const stage of stages) await user.type(screen.getByLabelText(stage + ' by hand'), '10')
  expect(screen.getByText('40')).toBeTruthy()
  expect(screen.getByText('Incomplete')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Save times' }))
  expect(calls[0].body).toMatchObject({
    baseline: { manual: 40, assisted: null, stages: { retry: { manual: 10, assisted: null } } },
  })
})

it('saves prices and reports a refused one', async () => {
  serve({ 'PUT projects/1/settings': new Error('Input should be greater than 0') })
  const user = userEvent.setup()
  show(insights())
  await user.type(screen.getByLabelText('New input'), '2.5')
  await user.click(screen.getByRole('button', { name: 'Save prices' }))
  expect(calls[0].body).toMatchObject({ rates: { input: 2.5, cached: null } })
  expect((await screen.findByRole('alert')).textContent).toContain('greater than 0')
})

it('evaluates independent labels in the browser', async () => {
  const user = userEvent.setup()
  show(insights())
  await user.click(screen.getByRole('button', { name: 'Triage quality' }))
  const labels = [
    { id: 'a', reference: 'BACKGROUND_IDLE', prediction: 'BACKGROUND_IDLE', confidence: 'high' },
    { id: 'b', reference: 'BACKGROUND_IDLE', prediction: 'DEAD_CODE', confidence: 'high' },
  ]
  const input = screen.getByLabelText('Adjudicated pilot JSON')
  await user.upload(input, new File([JSON.stringify(labels)], 'pilot.json', { type: 'application/json' }))
  expect(await screen.findByText(/95% interval 9% to 91%/)).toBeTruthy()
  expect(screen.getByText(/errors first: b/)).toBeTruthy()
  expect(calls).toEqual([])
  await user.upload(input, new File(['[]'], 'empty.json', { type: 'application/json' }))
  expect((await screen.findByRole('alert')).textContent).toContain('non-empty')
})

it('lists recorded software checks and opens the failed suite', async () => {
  const checks: Checks = {
    recorded: 1000,
    python: '3.13',
    system: 'Windows',
    commit: 'abc1234',
    modified: true,
    suites: [
      {
        name: 'test_app',
        area: 'backend',
        seconds: 1,
        tests: [{ name: 'test_a_run_stops', state: 'failed' }],
      },
      {
        name: 'src/lib/run.test.ts',
        area: 'frontend',
        seconds: 1,
        tests: [{ name: 'merges', state: 'passed' }],
      },
    ],
  }
  serve({ 'GET checks': checks })
  const user = userEvent.setup()
  show(insights())
  await user.click(screen.getByRole('button', { name: 'Software checks' }))
  expect(await screen.findByText('1 failure')).toBeTruthy()
  expect(screen.getByText('a run stops').closest('details')!.open).toBe(true)
  expect(screen.getByText('merges').closest('details')!.open).toBe(false)
  expect(screen.getByText('With changes that are not committed')).toBeTruthy()
  expect(readable('src/lib/run.test.ts')).toBe('run')
})

it('explains how to record checks when there are none', async () => {
  serve({ 'GET checks': null })
  const user = userEvent.setup()
  show(insights())
  await user.click(screen.getByRole('button', { name: 'Software checks' }))
  expect(await screen.findByText(/tools\/record_checks.py/)).toBeTruthy()
  expect(screen.getByText('Readiness of this project')).toBeTruthy()
})

it('starts an empty project with its next step', async () => {
  const go = vi.fn<Navigate>()
  render(<Overview project={project()} runs={[]} data={insights()} go={go} />)
  await userEvent.click(screen.getByRole('button', { name: 'Open test runs' }))
  expect(go).toHaveBeenCalledWith('history')
})

it('leads from the coverage trend to the run behind it', async () => {
  const go = vi.fn<Navigate>()
  const trend = [
    { id: 1, run_id: 7, core: 'F', new: 40, reached: 40, name: 'a' },
    { id: 2, run_id: 8, core: 'F', new: 5, reached: 45, name: 'b' },
  ]
  render(
    <Overview
      project={project()}
      runs={[run({ id: 8 }), run()]}
      data={insights({ trend, total: 90, reached: 45, open: 2 })}
      go={go}
    />,
  )
  const user = userEvent.setup()
  await user.selectOptions(screen.getByLabelText('Inspect recording'), 'Run #7 · F')
  await user.click(screen.getByRole('button', { name: 'Open' }))
  expect(go).toHaveBeenCalledWith(7, undefined)
  await user.click(screen.getByRole('button', { name: 'Full analysis' }))
  expect(screen.getByText('Run comparison')).toBeTruthy()
})
