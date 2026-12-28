import { expect, it } from 'vitest'
import { sorted } from './sort'

it('sorts numbers and text in both directions', () => {
  expect(sorted([2, 10, 1], (n) => n, false)).toEqual([1, 2, 10])
  expect(sorted([2, 10, 1], (n) => n, true)).toEqual([10, 2, 1])
  expect(sorted(['step10', 'Step2', 'boot'], (s) => s, false)).toEqual(['boot', 'Step2', 'step10'])
})

it('keeps rows without a value at the end, and the order of equal rows', () => {
  const rows = [
    { id: 'a', n: null },
    { id: 'b', n: 0 },
    { id: 'c', n: 5 },
    { id: 'd', n: 0 },
  ]
  const ids = (down: boolean) => sorted(rows, (r) => r.n, down).map((r) => r.id)
  expect(ids(false)).toEqual(['b', 'd', 'c', 'a'])
  expect(ids(true)).toEqual(['c', 'b', 'd', 'a'])
})
