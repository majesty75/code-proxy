import type { Cause, Chosen, LeftOut, Numbers } from './api'
import categories from './categories.json'

export const CAUSES: Record<Cause, { title: string; next: string; meaning?: string; signal?: string }> =
  categories
export const ALL = Object.keys(CAUSES) as Cause[]
/** What a line is before the agent has looked at it. These are no categories. */
export const STATUSES: readonly Cause[] = ['OPEN', 'NOT_MEASURED']
export const CHOSEN = ALL.filter((c): c is Chosen => !STATUSES.includes(c))
/** The answer when no other category fits. It cannot be switched off. The same as in gaps.py. */
export const FALLBACK: Chosen = 'GENUINE_TEST_GAP'
/** Categories that say a normal test cannot or need not reach the code. The same as in insights/evidence.py. */
export const EXCLUSIONS: readonly Chosen[] = [
  'INIT_BOOT',
  'CONFIG_DISABLED',
  'EMULATOR_ONLY',
  'DEAD_CODE',
  'TEST_HARNESS_ONLY',
  'DEBUG',
  'UNATTRIBUTABLE',
  'UNIT_TEST_COVERED',
]

/** Why triage leaves out a gap. The reasons come from scope.py. */
export const LEFT_OUT: Record<LeftOut, { title: string; text: string }> = {
  follows: {
    title: 'Follows from another gap',
    text: 'The function did not run because nothing that calls it ran. The gap where the calls stop explains it.',
  },
  elsewhere: { title: 'Not next to this run', text: 'Another recording ran the code next to it.' },
  no_way: {
    title: 'No known caller',
    text: 'Neither the AXF nor the source shows how the function is entered.',
  },
  no_map: {
    title: 'Callers unknown',
    text: 'The AXF is not read yet, so nothing shows who calls the function.',
  },
  no_source: {
    title: 'No source',
    text: 'The project folder does not have the file, such as for a library of the compiler.',
  },
  skipped: { title: 'Skipped folder', text: 'The project setup leaves out this file or folder.' },
  small: { title: 'Too small', text: 'It has fewer lines than the project setup asks for.' },
}

/** Categories that a test can help with. The same as in testwriter.py. */
export const TESTABLE: readonly Chosen[] = [
  'GENUINE_TEST_GAP',
  'LOAD_PERFORMANCE',
  'FAULT_INJECTION',
  'BACKGROUND_IDLE',
]

/** The category with the most missed lines, and its share of them. Lines that were not measured only
 * count when nothing is known to be missed. */
export function mainCause(causes: Numbers['causes']): { cause: Cause; part: number; whole: number } | null {
  const found = ALL.filter((c) => causes[c])
  const missed = found.filter((c) => c !== 'NOT_MEASURED')
  const pool = missed.length ? missed : found
  if (!pool.length) return null
  const lines = (c: Cause) => causes[c] ?? 0
  const cause = pool.reduce((best, c) => (lines(c) > lines(best) ? c : best))
  return { cause, part: lines(cause), whole: pool.reduce((sum, c) => sum + lines(c), 0) }
}
