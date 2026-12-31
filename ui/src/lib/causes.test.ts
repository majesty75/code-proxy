import { expect, it } from 'vitest'
import { mainCause } from './causes'

it('takes the category with the most missed lines', () => {
  expect(mainCause({ GENUINE_TEST_GAP: 2, BACKGROUND_IDLE: 5, OPEN: 1 })).toEqual({
    cause: 'BACKGROUND_IDLE',
    part: 5,
    whole: 8,
  })
  expect(mainCause({})).toBeNull()
})

it('counts lines that no recording can judge only when nothing is known to be missed', () => {
  expect(mainCause({ NOT_MEASURED: 40, FAULT_INJECTION: 1 })?.cause).toBe('FAULT_INJECTION')
  expect(mainCause({ NOT_MEASURED: 40 })).toEqual({ cause: 'NOT_MEASURED', part: 40, whole: 40 })
})
