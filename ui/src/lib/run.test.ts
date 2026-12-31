import { describe, expect, it } from 'vitest'
import type { Run, RunEvent, Step } from './api'
import { bytes, duration, fileName, livePhase, merge, phases, runName, share, shortCommand } from './run'

const steps: Step[] = [
  { id: 'board', phase: 'Board', title: '' },
  { id: 'push', phase: 'Board', title: '' },
  { id: 'record', phase: 'Recording', title: '' },
]
let id = 0
const event = (step: string, kind: RunEvent['kind'], ts = 0): RunEvent => ({
  id: ++id,
  run_id: 1,
  ts,
  step,
  kind,
  node: '',
  text: '',
})
const run = (status: Run['status']) => ({ status }) as Run
const states = (status: Run['status'], events: RunEvent[]) =>
  phases(steps, run(status), events).flatMap((p) => p.steps.map((s) => s.status))

describe('phases', () => {
  it('follows the running step', () => {
    const events = [
      event('board', 'start', 1),
      event('board', 'log', 2),
      event('board', 'done', 4),
      event('push', 'start', 4),
    ]
    const all = phases(steps, run('running'), events)
    expect(all.map((p) => [p.name, p.status])).toEqual([
      ['Board', 'active'],
      ['Recording', 'idle'],
    ])
    expect(all[0].steps.map((s) => [s.status, s.seconds])).toEqual([
      ['done', 3],
      ['active', null],
    ])
    expect(all[0].events).toHaveLength(4)
    expect(livePhase(all).name).toBe('Board')
  })
  it('never leaves a step active after the run has ended', () => {
    const start = [event('board', 'start')]
    expect(states('interrupted', start)[0]).toBe('stopped')
    expect(states('failed', start)[0]).toBe('failed')
    expect(states('stopped', [...start, event('board', 'failed')])[0]).toBe('stopped')
  })
  it('shows the first phase before a run and the last one after it', () => {
    expect(livePhase(phases(steps, null, [])).name).toBe('Board')
    const all = steps.flatMap((s) => [event(s.id, 'start'), event(s.id, 'done')])
    expect(livePhase(phases(steps, run('done'), all)).name).toBe('Recording')
  })
})

it('merges the stream and a reload without repeats', () => {
  const [a, b, c] = [event('board', 'start'), event('board', 'log'), event('board', 'done')]
  expect(merge([a, c], [a, b, c])).toEqual([a, b, c])
  expect(merge([a], [b])).toEqual([a, b])
})

it('never rounds a share to 0% or 100%', () => {
  expect([share(0, 0), share(0, 9), share(9, 9), share(1, 3)]).toEqual(['—', '0%', '100%', '33.3%'])
  expect([share(1, 1e6), share(1e6 - 1, 1e6)]).toEqual(['0.1%', '99.9%'])
})

it('formats values', () => {
  expect(duration(3725)).toBe('1 h 2 min')
  expect(duration(65)).toBe('1 min 5 s')
  expect(bytes(1536)).toBe('1.5 KB')
  expect(bytes(5 * 1024 ** 3)).toBe('5.0 GB')
  expect(shortCommand('./UfsTester -i a b')).toBe('-i a b')
  expect(shortCommand('./UfsTester')).toBe('./UfsTester')
  const named = (imported: boolean) => ({ inputs: { command: 'Night test', imported } }) as Run
  expect([runName(named(true)), runName(named(false))]).toEqual(['Night test', 'test'])
  expect(fileName('C:\\a\\b.ko')).toBe('b.ko')
})
