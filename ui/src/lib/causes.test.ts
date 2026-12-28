import { expect, it } from 'vitest'
import { mainCause } from './causes'

it('takes the category with the most missed lines', () => {
  expect(mainCause({ HOST_TEST_GAP: 2, BACKGROUND: 5, OPEN: 1 })).toEqual({
    cause: 'BACKGROUND',
    part: 5,
    whole: 8,
  })
  expect(mainCause({})).toBeNull()
})

it('counts lines that no recording can judge only when nothing is known to be missed', () => {
  expect(mainCause({ OVERLAY_UNRESOLVED: 40, ERROR_RECOVERY: 1 })?.cause).toBe('ERROR_RECOVERY')
  expect(mainCause({ OVERLAY_UNRESOLVED: 40 })).toEqual({ cause: 'OVERLAY_UNRESOLVED', part: 40, whole: 40 })
})
