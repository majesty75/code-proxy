import type { ReactNode } from 'react'
import { Inbox } from 'lucide-react'

type Content = { children: ReactNode }

export function Badge({ children, tone = '' }: Content & { tone?: string }) {
  return <span className={'badge ' + tone}>{children}</span>
}

export function Metric({ label, value, detail }: { label: ReactNode; value: ReactNode; detail: ReactNode }) {
  return (
    <div className="metric">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </div>
  )
}

export function Empty({ children }: Content) {
  return (
    <div className="empty">
      <Inbox />
      {children}
    </div>
  )
}

export function Notice({ children }: Content) {
  return children ? (
    <div role="alert" className="notice">
      {children}
    </div>
  ) : null
}
