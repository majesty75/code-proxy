import type { ReactNode } from 'react'

type Content = { children: ReactNode }

export function Table({ columns, children }: Content & { columns: string[] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
