export type Value = string | number | null | undefined
const text = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })

/** Sorts a copy. Rows without a value stay at the end in both directions, and equal rows keep their order. */
export function sorted<T>(rows: readonly T[], by: (row: T) => Value, down: boolean): T[] {
  return [...rows].sort((a, b) => {
    const [x, y] = [by(a) ?? null, by(b) ?? null]
    if (x === null || y === null) return Number(x === null) - Number(y === null)
    const order = typeof x === 'number' && typeof y === 'number' ? x - y : text.compare(String(x), String(y))
    return down ? -order : order
  })
}
