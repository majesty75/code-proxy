import { useState } from 'react'
import { Download, Plus, Trash2, Upload } from 'lucide-react'
import { Badge, Button, Empty, Heading, Panel, Table, Toggle } from '../../components/ui'
import type { Project, Run } from '../../lib/api'
import type { Navigate } from '../../app/navigation'
import { duration, started } from '../../lib/run'
import { DeleteRuns } from './DeleteRuns'
import { importable, ImportRun } from './ImportRun'
import { download, failed, outcome, tokens } from './metrics'

export function RunActions({ project, runs, go }: { project: Project; runs: Run[]; go: Navigate }) {
  const [importing, open] = useState(false)
  const possible = importable(project).length > 0
  return (
    <>
      {importing && <ImportRun project={project} close={() => open(false)} done={go} />}
      <Button disabled={!runs.length} onClick={() => download(runs)}>
        <Download />
        Export runs
      </Button>
      <Button
        disabled={!possible}
        title={possible ? undefined : 'Add an AXF file for a core first'}
        onClick={() => open(true)}
      >
        <Upload />
        Import test run
      </Button>
      <Button variant="primary" onClick={() => go('new')}>
        <Plus />
        New test run
      </Button>
    </>
  )
}
export function History({
  project,
  runs,
  go,
  filter = '',
}: {
  project: Project
  runs: Run[]
  go: Navigate
  filter?: string
}) {
  const [core, pick] = useState(filter.startsWith('core-') ? filter.slice(5) : '')
  const [status, select] = useState(filter === 'failed' ? 'Failures' : '')
  const [query, search] = useState('')
  const [marked, mark] = useState<number[]>([])
  const [deleting, ask] = useState<Run[]>()
  const filtered = runs.filter(
    (r) =>
      (!core || core === r.inputs.core) &&
      (!status || (status === 'Failures' ? failed(r) : status === outcome(r))) &&
      ('#' + r.id + ' ' + r.inputs.command).toLowerCase().includes(query.toLowerCase()),
  )
  const ended = filtered.filter((r) => r.status !== 'running')
  const imported = filtered.filter((r) => r.inputs.imported).length
  // Only what the page shows. A filter must not hide what will be deleted.
  const chosen = ended.filter((r) => marked.includes(r.id))
  return (
    <>
      <Heading
        tag={
          <>
            <Badge>{filtered.length}</Badge>
            {imported > 0 && <small>{imported} imported</small>}
          </>
        }
        actions={
          <>
            <Button variant="danger" disabled={!chosen.length} onClick={() => ask(chosen)}>
              <Trash2 />
              Delete selected{chosen.length > 0 && ` (${chosen.length})`}
            </Button>
            <RunActions project={project} runs={filtered} go={go} />
          </>
        }
      >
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
        {ended.length > 1 && (
          <Toggle
            checked={chosen.length === ended.length}
            onChange={(on) => mark(on ? ended.map((r) => r.id) : [])}
          >
            Select all {ended.length}
          </Toggle>
        )}
        <Panel>
          {!filtered.length ? (
            <Empty>No matching runs</Empty>
          ) : (
            <Table
              columns={[
                'Select',
                'Run',
                'Command',
                'Core',
                'Result',
                'Started',
                'Duration',
                'New lines',
                'Tokens',
              ]}
            >
              {filtered.map((r) => (
                <tr key={r.id}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={'Select run #' + r.id}
                      disabled={r.status === 'running'}
                      checked={chosen.includes(r)}
                      onChange={(e) =>
                        mark(e.target.checked ? [...marked, r.id] : marked.filter((id) => id !== r.id))
                      }
                    />
                  </td>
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
                  <td>{r.finished && !r.inputs.imported ? duration(r.finished - r.created) : '—'}</td>
                  <td>{r.result.coverage?.new ?? '—'}</td>
                  <td>{tokens(r.result.usage)}</td>
                </tr>
              ))}
            </Table>
          )}
        </Panel>
      </div>
      {deleting && <DeleteRuns runs={deleting} close={() => ask(undefined)} done={() => ask(undefined)} />}
    </>
  )
}
