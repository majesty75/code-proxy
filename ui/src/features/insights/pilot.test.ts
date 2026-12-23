import { it, expect } from 'vitest'
import { interval, scorePilot } from './pilot'

const correct = { id: 'a', reference: 'HOST_TEST_GAP', prediction: 'HOST_TEST_GAP', confidence: 'high' }
it('includes abstentions and failed predictions in exact accuracy', () => {
  const pilot = scorePilot([
    correct,
    { ...correct, id: 'b', prediction: 'UNKNOWN', confidence: 'low' },
    { ...correct, id: 'c', prediction: 'BACKGROUND' },
    { ...correct, id: 'd', prediction: null },
  ])
  expect(pilot).toMatchObject({ total: 4, correct: 1, unknown: 1, failures: 1, high: 2, errors: ['c'] })
  expect(pilot.matrix.get('HOST_TEST_GAP')?.get('Failed')).toBe(1)
})
it('rejects duplicate and malformed reference cases', () => {
  for (const raw of [
    [],
    [correct, correct],
    [{ ...correct, reference: 'UNKNOWN' }],
    [{ ...correct, prediction: 'OPEN' }],
  ])
    expect(() => scorePilot(raw)).toThrow(/case/i)
})
it('separates confidence levels, recall and wrong exclusions', () => {
  const pilot = scorePilot([
    correct,
    { ...correct, id: 'b', prediction: 'DEAD_CODE_CANDIDATE', confidence: 'low' },
    { ...correct, id: 'c', reference: 'POWER_OR_BOOT', prediction: 'DEVICE_VARIANT', confidence: 'low' },
  ])
  expect(pilot.levels).toMatchObject({ high: { correct: 1, total: 1 }, low: { correct: 0, total: 2 } })
  expect(pilot.recall.get('HOST_TEST_GAP')).toEqual({ correct: 1, total: 2 })
  // The last one names the wrong reason, but a test could not reach that code either.
  expect(pilot.exclusions).toEqual({ wrong: 1, total: 2 })
})
it('keeps the interval inside 0 to 1 and wide for few cases', () => {
  expect(interval({ correct: 0, total: 0 })).toBeNull()
  const [low, high] = interval({ correct: 3, total: 3 })!
  expect(low).toBeCloseTo(0.438, 2)
  expect(high).toBe(1)
})
