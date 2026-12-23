import { describe, it, expect } from 'vitest'
import type { Run } from '../../lib/api'
import { cost, effort, money, outcome, runTokens, runsCsv, throughput, tokens } from './metrics'

const run: Run = {
  id: 3,
  project_id: 1,
  created: 1,
  finished: 2,
  status: 'done',
  simulated: false,
  message: '',
  inputs: { core: 'DSP0', command: '=SUM(1,2)' },
  result: {},
}
const receipt = { input: 100, cached: 75, output: 12, reported: 1, attempts: 2, partial: true }
describe('evidence accounting', () => {
  it('separates workflow completion from passing assertions', () => {
    expect(outcome(run)).toBe('Finished')
    const test = { ended: 'finished' as const, passed: 1, failed: 0, exit_code: 0 }
    expect(outcome({ ...run, result: { test } })).toBe('Passed')
    expect(outcome({ ...run, result: { test: { ...test, failed: 1 } } })).toBe('Test failed')
    expect(outcome({ ...run, result: { test: { ...test, exit_code: 3 } } })).toBe('Test failed')
  })
  it('preserves negative estimates and withholds missing baselines', () => {
    expect(effort({ manual: 1, assisted: 7 }, 10)).toBe(-1)
    expect(effort({ manual: null, assisted: 0 }, 12)).toBeNull()
    expect(effort({ manual: 18, assisted: 7.2 }, 100)).toBe(18)
    expect(effort({ manual: 18, assisted: 7.2 }, 0)).toBeNull()
  })
  it('does not double count cached input or include simulations in measured totals', () => {
    const metered = { ...run, result: { usage: receipt } }
    expect(tokens(receipt)).toBe('≥ 112')
    expect(tokens()).toBe('—')
    expect(runTokens([metered, { ...metered, simulated: true }])).toBe('≥ 112')
  })
  it('quotes commands and protects spreadsheets from formulas', () => {
    expect(runsCsv([run])).toContain('"\'=SUM(1,2)"')
  })
  it('charges cached input at its own price and needs every price', () => {
    const rates = { currency: 'USD', input: 2, cached: 0.5, output: 10 }
    const used = { ...receipt, input: 3_000_000, cached: 1_000_000, output: 500_000 }
    expect(cost(used, rates)).toBe(9.5)
    expect(cost(used, { ...rates, cached: null })).toBeNull()
    expect(cost({ ...used, reported: 0 }, rates)).toBeNull()
    expect(money(null, 'USD')).toBe('—')
  })
  it('works out the throughput from totals and skips samples without a usable distance', () => {
    const at = (t: number, records: number) => ({ t, records, passed: 0, failed: 0 })
    const points = throughput([at(0, 0), at(2, 400), at(2.4, 9000), at(6, 1200), at(8, 100)])
    expect(points.map((p) => [p.at, p.value])).toEqual([
      [2, 200],
      [6, 200],
    ])
    expect(throughput([])).toEqual([])
  })
})
