import type { Cause, Numbers } from '../../lib/api'
import { ALL, CAUSES, mainCause } from '../../lib/causes'
import { share } from '../../lib/run'
import { count } from '../runs/metrics'

/** What a line can be: it ran, it ran partly, or the category that says why it did not run. */
type Mark = Cause | 'RAN' | 'PARTLY'
type Lines = Pick<Numbers, 'hit' | 'partial' | 'causes'>

const title = (mark: Mark) => (mark === 'RAN' ? 'Ran' : mark === 'PARTLY' ? 'Partly ran' : CAUSES[mark].title)

/** The color of a category. It is the same on every screen. Always show it next to the name. */
export const Swatch = ({ mark }: { mark: Mark }) => <i className="swatch" data-cause={mark} aria-hidden />

function parts(row: Lines) {
  const marks: { mark: Mark; lines: number }[] = [
    { mark: 'RAN', lines: row.hit },
    { mark: 'PARTLY', lines: row.partial },
    ...ALL.map((mark) => ({ mark, lines: row.causes[mark] ?? 0 })),
  ]
  return { marks, total: marks.reduce((sum, m) => sum + m.lines, 0) }
}

/** All lines with code, split into those that ran and the reasons of the others. */
export function CategoryBar({ row, label }: { row: Lines; label: string }) {
  const { marks, total } = parts(row)
  const shown = marks.filter((m) => m.lines)
  const say = (m: (typeof marks)[number]) =>
    title(m.mark) + ' ' + share(m.lines, total) + ', ' + count(m.lines) + ' of ' + count(total) + ' lines'
  return (
    <div className="track" role="img" aria-label={label + '. ' + shown.map(say).join('. ')}>
      {shown.map((m) => (
        <i key={m.mark} data-cause={m.mark} style={{ flexGrow: m.lines }} title={say(m)} />
      ))}
    </div>
  )
}

/** The names and shares of the colors. always: categories to list even when no line has them.
 * With pick, a category is a button that filters by it. */
export function CategoryLegend({
  row,
  always = [],
  picked,
  pick,
}: {
  row: Lines
  always?: readonly Cause[]
  picked?: string
  pick?: (cause: string) => void
}) {
  const { marks, total } = parts(row)
  return (
    <ul className="legend">
      {marks
        .filter((m) => m.lines || always.some((c) => c === m.mark))
        .map(({ mark, lines }) => {
          const entry = (
            <>
              <Swatch mark={mark} />
              {title(mark)}
              <strong>{share(lines, total)}</strong>
              <small>{count(lines)}</small>
            </>
          )
          return (
            <li key={mark}>
              {pick && lines && mark !== 'RAN' && mark !== 'PARTLY' ? (
                <button
                  className="key"
                  aria-pressed={picked === mark}
                  title={CAUSES[mark].next}
                  onClick={() => pick(picked === mark ? '' : mark)}
                >
                  {entry}
                </button>
              ) : (
                <span className={'key' + (lines ? '' : ' none')}>{entry}</span>
              )}
            </li>
          )
        })}
    </ul>
  )
}

/** The main reason of a module or function, in words and color. */
export function MainCause({ causes }: Pick<Numbers, 'causes'>) {
  const main = mainCause(causes)
  if (!main) return <span className="sub">All lines ran</span>
  return (
    <span className="key" title={count(main.part) + ' of ' + count(main.whole) + ' lines that did not run'}>
      <Swatch mark={main.cause} />
      {CAUSES[main.cause].title}
      <small>{share(main.part, main.whole)}</small>
    </span>
  )
}
