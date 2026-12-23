import { useState } from 'react'
import { ticks } from './scale'

/** at: position on the horizontal axis, which starts at zero. */
export type Point = { at: number; value: number; label: string; detail?: string }
type Props = {
  points: Point[]
  /** Describes the chart for people who do not see it. */
  label: string
  /** Top of the vertical axis. By default a round number above the largest value. */
  max?: number
  format: (value: number) => string
  /** Steps hold their value until the next point. Use them for totals that jump. */
  step?: boolean
  /** The point to mark while the pointer is elsewhere. */
  selected?: number
  /** A click on a point. The page needs a control that does the same from the keyboard. */
  onSelect?: (index: number) => void
  axis: (point: Point) => string
}
const [LEFT, RIGHT, TOP, BOTTOM, WIDTH, HEIGHT] = [54, 626, 12, 186, 640, 214]

/** One series over an ordered axis, with a crosshair and a tooltip. */
export function AreaChart({ points, label, max, format, step, selected, onSelect, axis }: Props) {
  const [hover, setHover] = useState<number>()
  const levels = max === undefined ? ticks(Math.max(...points.map((p) => p.value))) : ticks(max)
  const top = max ?? levels.at(-1)!
  // A step holds its value, so the last one gets room to do so.
  const end = (points.at(-1)?.at ?? 0) + (step ? 0.5 : 0) || 1
  const x = (p: Point) => LEFT + ((RIGHT - LEFT) * p.at) / end
  const y = (value: number) => BOTTOM - ((BOTTOM - TOP) * value) / top
  const index = Math.min(hover ?? selected ?? points.length - 1, points.length - 1)
  const current = points[index]
  if (!current) return null
  const line = step
    ? `M${LEFT} ${BOTTOM} ` + points.map((p) => `H${x(p)}V${y(p.value)}`).join(' ') + `H${RIGHT}`
    : 'M' + points.map((p) => `${x(p)} ${y(p.value)}`).join(' L')
  const base = step ? LEFT : x(points[0])
  const every = Math.max(1, Math.ceil(points.length / 5))
  function nearest(clientX: number, box: DOMRect) {
    const at = ((((clientX - box.left) / box.width) * WIDTH - LEFT) / (RIGHT - LEFT)) * end
    return points.reduce((best, p, i) => (Math.abs(p.at - at) < Math.abs(points[best].at - at) ? i : best), 0)
  }
  return (
    <div className="plot">
      {/* oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions */}
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={label}
        onPointerMove={(e) => setHover(nearest(e.clientX, e.currentTarget.getBoundingClientRect()))}
        onPointerLeave={() => setHover(undefined)}
        onClick={() => onSelect?.(index)}
      >
        {levels.map((level) => (
          <g key={level} transform={`translate(0,${y(level)})`}>
            <text x={LEFT - 10} y={4} textAnchor="end">
              {format(level)}
            </text>
            <line x1={LEFT} x2={RIGHT} className="gridline" />
          </g>
        ))}
        <path d={`${line} V${BOTTOM} H${base} Z`} className="area" />
        <path d={line} className="line" />
        {hover !== undefined && (
          <line x1={x(current)} x2={x(current)} y1={TOP} y2={BOTTOM} className="cross" />
        )}
        <circle cx={x(current)} cy={y(current.value)} r={5} className="dot" />
        {points.map(
          (p, i) =>
            i % every === 0 && (
              <text key={p.at} x={x(p)} y={HEIGHT - 6} textAnchor="middle">
                {axis(p)}
              </text>
            ),
        )}
      </svg>
      {hover !== undefined && (
        <div
          className={'tooltip ' + (x(current) > WIDTH / 2 ? 'before' : '')}
          style={{ left: (100 * x(current)) / WIDTH + '%' }}
        >
          <strong>{format(current.value)}</strong>
          <span>{current.label}</span>
          {current.detail && <span>{current.detail}</span>}
        </div>
      )}
    </div>
  )
}
