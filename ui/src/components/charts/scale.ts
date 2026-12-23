/** Round axis values from zero to at least max. */
export function ticks(max: number, steps = 4): number[] {
  if (!(max > 0)) return [0, 1]
  const raw = max / steps
  const unit = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * unit).find((size) => size >= raw * 0.999)!
  const count = Math.ceil((max / step) * 0.999)
  return Array.from({ length: count + 1 }, (_, i) => i * step)
}

/** 1,240 becomes 1.2K, for axes. */
export const compact = (n: number) =>
  n.toLocaleString('en', { notation: 'compact', maximumFractionDigits: 1 })
