import type { ReactNode } from 'react'

type Content = { children: ReactNode }

export function Panel({
  title,
  action,
  children,
  className = '',
}: Content & { title?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <section className={'panel ' + className}>
      {title && (
        <header className="panel-title">
          <h2>{title}</h2>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function Heading({ children, actions, tag }: Content & { actions?: ReactNode; tag?: ReactNode }) {
  return (
    <header className="heading">
      <div className="row">
        <h1>{children}</h1>
        {tag}
      </div>
      <div className="row">{actions}</div>
    </header>
  )
}
