import type { Cause, Chosen } from './api'
import categories from './categories.json'

export const CAUSES: Record<Cause, { title: string; next: string }> = categories
export const ALL = Object.keys(CAUSES) as Cause[]
export const CHOSEN = ALL.filter(
  (c): c is Chosen => !['OPEN', 'CORE_UNMEASURED', 'OVERLAY_UNRESOLVED', 'TRACE_UNRELIABLE'].includes(c),
)
/** Categories that say a normal test cannot or need not reach the code. */
export const EXCLUSIONS: readonly Chosen[] = ['DEAD_CODE_CANDIDATE', 'DEVICE_VARIANT', 'POWER_OR_BOOT']
