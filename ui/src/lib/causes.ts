import type { Cause, Chosen, Numbers } from './api'
import categories from './categories.json'

export const CAUSES: Record<Cause, { title: string; next: string }> = categories
export const ALL = Object.keys(CAUSES) as Cause[]
/** The harness sets these for lines that no recording can judge. */
const UNPROVEN: readonly Cause[] = ['CORE_UNMEASURED', 'OVERLAY_UNRESOLVED', 'TRACE_UNRELIABLE']
export const CHOSEN = ALL.filter((c): c is Chosen => c !== 'OPEN' && !UNPROVEN.includes(c))
/** Categories that say a normal test cannot or need not reach the code. */
export const EXCLUSIONS: readonly Chosen[] = ['DEAD_CODE_CANDIDATE', 'DEVICE_VARIANT', 'POWER_OR_BOOT']

/** Categories that a test can help with. The same as in testwriter.py. */
export const TESTABLE: readonly Chosen[] = [
  'HOST_TEST_GAP',
  'STATE_DEPENDENT',
  'BACKGROUND',
  'ERROR_RECOVERY',
]

/** The category with the most missed lines, and its share of them. Lines that no recording can judge only
 * count when nothing is known to be missed. */
export function mainCause(causes: Numbers['causes']): { cause: Cause; part: number; whole: number } | null {
  const found = ALL.filter((c) => causes[c])
  const missed = found.filter((c) => !UNPROVEN.includes(c))
  const pool = missed.length ? missed : found
  if (!pool.length) return null
  const lines = (c: Cause) => causes[c] ?? 0
  const cause = pool.reduce((best, c) => (lines(c) > lines(best) ? c : best))
  return { cause, part: lines(cause), whole: pool.reduce((sum, c) => sum + lines(c), 0) }
}
