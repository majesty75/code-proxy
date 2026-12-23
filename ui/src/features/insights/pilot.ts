import { CHOSEN, EXCLUSIONS } from '../../lib/causes'
import type { Chosen } from '../../lib/api'

export const LEVELS = ['high', 'medium', 'low'] as const
type Level = (typeof LEVELS)[number]
export type Tally = { correct: number; total: number }

const category = (v: unknown): v is Chosen => CHOSEN.some((key) => key === v)

/** The 95% Wilson interval of a share. It stays honest for few cases and for shares near 0 or 1. */
export function interval({ correct, total }: Tally): [number, number] | null {
  if (!total) return null
  const z = 1.96
  const p = correct / total
  const scale = 1 + z ** 2 / total
  const middle = (p + z ** 2 / (2 * total)) / scale
  const half = (z * Math.sqrt((p * (1 - p)) / total + z ** 2 / (4 * total ** 2))) / scale
  return [Math.max(0, middle - half), Math.min(1, middle + half)]
}

/** Compares predictions with labels that people agreed on without seeing them. */
export function scorePilot(raw: unknown) {
  if (!Array.isArray(raw) || !raw.length) throw new Error('Supply a non-empty array of adjudicated cases.')
  const ids = new Set<string>()
  let correct = 0,
    unknown = 0,
    failures = 0,
    high = 0
  const errors: string[] = []
  const levels: Record<Level, Tally> = {
    high: { correct: 0, total: 0 },
    medium: { correct: 0, total: 0 },
    low: { correct: 0, total: 0 },
  }
  const recall = new Map<Chosen, Tally>()
  // Predictions that a test cannot reach the code, and those of them that were wrong.
  const exclusions = { wrong: 0, total: 0 }
  const matrix = new Map<Chosen, Map<string, number>>()
  for (const item of raw) {
    if (!item || typeof item !== 'object') throw new Error('Invalid case')
    const { id, reference, prediction, confidence } = item as Record<string, unknown>
    if (
      typeof id !== 'string' ||
      !id.trim() ||
      ids.has(id) ||
      !category(reference) ||
      reference === 'UNKNOWN' ||
      (prediction !== null && (!category(prediction) || !LEVELS.some((level) => level === confidence)))
    )
      throw new Error('Check case IDs, categories and confidence.')
    ids.add(id)
    if (reference === prediction) correct++
    const own = recall.get(reference) ?? { correct: 0, total: 0 }
    recall.set(reference, {
      correct: own.correct + Number(reference === prediction),
      total: own.total + 1,
    })
    if (prediction === null) failures++
    else {
      const level = levels[confidence as Level]
      level.total++
      if (reference === prediction) level.correct++
      if (EXCLUSIONS.some((key) => key === prediction)) {
        exclusions.total++
        if (!EXCLUSIONS.includes(reference)) exclusions.wrong++
      }
    }
    if (prediction === 'UNKNOWN') unknown++
    if (confidence === 'high' && prediction !== null) {
      high++
      if (reference !== prediction) errors.push(id)
    }
    const row = matrix.get(reference) ?? new Map<string, number>()
    const key = prediction ?? 'Failed'
    row.set(key, (row.get(key) ?? 0) + 1)
    matrix.set(reference, row)
  }
  return { correct, unknown, failures, high, errors, matrix, levels, recall, exclusions, total: ids.size }
}
