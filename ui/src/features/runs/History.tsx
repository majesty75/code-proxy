import { useState } from 'react'
import { Download, Plus } from 'lucide-react'
import { Badge, Button, Empty, Heading, Panel, Table } from '../../components/ui'
import type { Run } from '../../lib/api'
import type { Navigate } from '../../app/navigation'
import { duration, started } from '../../lib/run'
import { download, failed, outcome, tokens } from './metrics'

export function RunActions({ runs, go }: { runs: Run[]; go: Navigate }) {
  return (
    <>
      <Button disabled={!runs.length} onClick={() => download(runs)}>
        <Download />
        Export runs
      </Button>
      <Button variant="primary" onClick={() => go('new')}>
        <Plus />
        New test run
      </Button>
    </>
  )
}
export function History({ runs, go, filter = '' }: { runs: Run[]; go: Navigate; filter?: string }) {
  const [core, pick] = useState(filter.startsWith('core-') ? filter.slice(5) : '')
  const [status, select] = useState(filter === 'failed' ? 'Failures' : '')
  const [query, search] = useState('')
  const filtered = runs.filter(
    (r) =>
      (!core || core === r.inputs.core) &&
      (!status || (status === 'Failures' ? failed(r) : status === outcome(r))) &&
      ('#' + r.id + ' ' + r.inputs.command).toLowerCase().includes(query.toLowerCase()),
  )
  return (
    <>
      <Heading tag={<Badge>{filtered.length}</Badge>} actions={<RunActions runs={filtered} go={go} />}>
        Test runs
      </Heading>
      <div className="stack">
        <div className="row">
          <input
            aria-label="Search runs"
            placeholder="Enter run ID or command"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <select
            className="compact"
            aria-label="Filter core"
            value={core}
            onChange={(e) => pick(e.target.value)}
          >
            <option value="">All cores</option>
            {[...new Set([...runs.map((r) => r.inputs.core), core])].filter(Boolean).map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
          <select
            className="compact"
            aria-label="Filter status"
            value={status}
            onChange={(e) => select(e.target.value)}
          >
            <option value="">All statuses</option>
            {[...new Set(['Failures', ...runs.map(outcome)])].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </div>
        <Panel>
          {!filtered.length ? (
            <Empty>No matching runs</Empty>
          ) : (
            <Table
              columns={['Run', 'Command', 'Core', 'Result', 'Started', 'Duration', 'New lines', 'Tokens']}
            >
              {filtered.map((r) => (
                <tr key={r.id}>
                  <td>
                    <Button variant="link" onClick={() => go(r.id)}>
                      #{r.id}
                    </Button>
                  </td>
                  <td>
                    <button className="mono file-label" title={r.inputs.command} onClick={() => go(r.id)}>
                      {r.inputs.command}
                    </button>
                    {r.simulated && <small>Simulated</small>}
                  </td>
                  <td>
                    <code className="nowrap">{r.inputs.core}</code>
                  </td>
                  <td>
                    <Badge tone={failed(r) ? 'bad' : r.status}>{outcome(r)}</Badge>
                  </td>
                  <td>{started(r.created)}</td>
                  <td>{r.finished ? duration(r.finished - r.created) : '—'}</td>
                  <td>{r.result.coverage?.new ?? '—'}</td>
                  <td>{tokens(r.result.usage)}</td>
                </tr>
              ))}
            </Table>
          )}
        </Panel>
      </div>
    </>
  )
}
