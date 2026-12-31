import type { ReactNode } from 'react'
import { Button, Notice, Panel, Table } from '../../components/ui'
import { api, type LeftOut, type Scope } from '../../lib/api'
import { useAction, useRead } from '../../lib/async'
import { LEFT_OUT } from '../../lib/causes'
import { count, noun } from '../runs/metrics'

/** What the triage agent would explain next, and why not the rest. run: only next to what this run executed. */
export function TriageScope({
  base,
  run,
  limit,
  busy,
  version,
  children,
}: {
  base: string
  run?: number
  limit: number
  busy: boolean
  version: number
  /** Controls that belong to the scope. */
  children?: ReactNode
}) {
  const { data: s, error } = useRead<Scope>(base + '/scope' + (run ? '?run=' + run : ''), version)
  const { pending, error: problem, execute } = useAction()
  const open = s ? s.total - s.explained - s.rejected : 0
  const reasons = Object.entries(s?.left_out ?? {}) as [LeftOut, number][]
  const next = Math.min(limit, s?.viable ?? 0)
  return (
    <Panel
      title="Triage"
      action={
        <Button
          variant="primary"
          disabled={pending || busy || !next}
          onClick={() => execute(() => api('POST', base + '/explain', { limit, ...(run && { run }) }))}
        >
          {next ? 'Explain ' + noun(next, 'gap') : 'Explain gaps'}
        </Button>
      }
    >
      <div className="pad stack">
        {children}
        <Notice>{error || problem}</Notice>
        {s && (
          <p>
            {!s.total ? (
              'There are no gaps. A line that did not run is a gap only after a complete recording.'
            ) : !open ? (
              'Every gap has a reason or a rejected answer.'
            ) : (
              <>
                <strong>
                  {count(s.viable)} of {noun(open, 'open gap')}
                </strong>{' '}
                {s.viable === 1 ? 'is' : 'are'} worth explaining, because code next to{' '}
                {s.viable === 1 ? 'it' : 'them'} ran{run ? ' in run #' + run : ''}.
              </>
            )}{' '}
            {s.explained > 0 && noun(s.explained, 'gap') + ' explained already. '}
            {s.rejected > 0 && noun(s.rejected, 'rejected answer') + ' to ask again by function.'}
          </p>
        )}
        {reasons.length > 0 && (
          <details>
            <summary>Why {count(reasons.reduce((sum, [, n]) => sum + n, 0))} are left out</summary>
            <Table columns={['Reason', 'Gaps', 'Meaning']}>
              {reasons
                .sort((a, b) => b[1] - a[1])
                .map(([reason, n]) => (
                  <tr key={reason}>
                    <td>{LEFT_OUT[reason].title}</td>
                    <td>{count(n)}</td>
                    <td>{LEFT_OUT[reason].text}</td>
                  </tr>
                ))}
            </Table>
            <p className="sub">To explain one of them anyway, open its file, module or function.</p>
          </details>
        )}
      </div>
    </Panel>
  )
}
