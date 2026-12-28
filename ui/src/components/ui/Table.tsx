import { useState, type ReactNode } from 'react'
import { ArrowDown, ArrowUp, ChevronsUpDown } from 'lucide-react'
import { sorted, type Value } from '../../lib/sort'

type Content = { children: ReactNode }

const Frame = ({ head, children }: Content & { head: ReactNode }) => (
  <div className="scroll">
    <table>
      <thead>
        <tr>{head}</tr>
      </thead>
      <tbody>{children}</tbody>
    </table>
  </div>
)

export function Table({ columns, children }: Content & { columns: string[] }) {
  return (
    <Frame
      head={columns.map((c) => (
        <th key={c}>{c}</th>
      ))}
    >
      {children}
    </Frame>
  )
}

/** by: the value to sort by. A column without it cannot be sorted. */
export type Column<T> = { title: string; by?: (row: T) => Value }

/** A table that sorts by a click on a column header. Numbers start with the largest, text with A.
 * The second click turns the order around, and the third one brings back the order of the rows. */
export function SortTable<T>({
  columns,
  rows,
  children,
}: {
  columns: Column<T>[]
  rows: readonly T[]
  children: (row: T) => ReactNode
}) {
  const [sort, set] = useState<{ column: number; down: boolean; turned: boolean } | null>(null)
  const by = sort && columns[sort.column]?.by
  function click(column: number) {
    if (sort?.column === column) return set(sort.turned ? null : { column, down: !sort.down, turned: true })
    const down = rows.some((row) => typeof columns[column].by?.(row) === 'number')
    set({ column, down, turned: false })
  }
  const head = columns.map((c, i) => {
    if (!c.by) return <th key={c.title}>{c.title}</th>
    const on = sort?.column === i
    const Icon = !on ? ChevronsUpDown : sort.down ? ArrowDown : ArrowUp
    return (
      <th key={c.title} aria-sort={on ? (sort.down ? 'descending' : 'ascending') : undefined}>
        <button type="button" className="sort" onClick={() => click(i)}>
          {c.title}
          <Icon aria-hidden />
        </button>
      </th>
    )
  })
  return <Frame head={head}>{(sort && by ? sorted(rows, by, sort.down) : rows).map(children)}</Frame>
}
