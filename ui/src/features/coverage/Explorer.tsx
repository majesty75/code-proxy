import { useState } from 'react'
import { Button, Empty, Notice, Panel, Table } from '../../components/ui'
import { type Gap, type ModuleRow, type FunctionRow, type Numbers } from '../../lib/api'
import { useRead } from '../../lib/async'
import { ALL, CAUSES } from '../../lib/causes'
import { noun } from '../runs/metrics'
import { share } from '../../lib/run'
import type { Target } from '../../app/navigation'
import { Evidence, type SymbolRef } from './Evidence'

type Scope = { base: string; version: number; busy: boolean }
/** target: what a link from another page points to. */
type Props = Scope & { target?: Target }

type QueueRow = Gap & SymbolRef & { importance: number | null }
export function Queue({ target, ...scope }: Props) {
  const [offset, skip] = useState(0)
  const [filter, choose] = useState('')
  const [q, search] = useState('')
  const [id, pick] = useState(target?.gap ?? '')
  const query = new URLSearchParams({
    priority: 'true',
    offset: String(offset),
    limit: '25',
    q,
    review: String(filter === 'review'),
    unexplained: String(filter === 'open'),
  })
  const { data, error } = useRead<{ eligible: number; gaps: QueueRow[] }>(
    scope.base + '/gaps?' + query,
    scope.version,
  )
  // The gap of a link can be on another page of the queue.
  const linked = target?.gap === id ? target : undefined
  const selected = data?.gaps.find((g) => g.id === id) ?? (linked && { ...linked, id }) ?? data?.gaps[0]
  return (
    <div className="stack">
      <div className="row">
        <input
          aria-label="Find a gap"
          placeholder="Enter function or file"
          value={q}
          onChange={(e) => {
            search(e.target.value)
            skip(0)
          }}
        />
        <select
          aria-label="Review status"
          value={filter}
          onChange={(e) => {
            choose(e.target.value)
            skip(0)
          }}
        >
          <option value="">All gaps</option>
          <option value="review">Needs review</option>
          <option value="open">Unexplained</option>
        </select>
      </div>
      <Notice>{error}</Notice>
      <div className="split queue">
        <Panel title="Review queue" action={<small>{noun(data?.eligible ?? 0, 'gap')}</small>}>
          {data && !data.gaps.length && <Empty>No gaps in this selection.</Empty>}
          {data?.gaps.map((g) => (
            <button
              key={g.id}
              className="gap"
              aria-pressed={selected?.id === g.id}
              onClick={() => pick(g.id)}
            >
              <span className="between">
                <code>{g.function || g.module}</code>
                <strong>{g.importance ?? '—'}</strong>
              </span>
              <small>
                {g.module} · {g.lines.length > 1 ? 'lines' : 'line'} {g.lines.join(', ')}
              </small>
              <span>
                {CAUSES[g.finding?.category ?? 'OPEN'].title}
                {g.finding?.to_review && ' · Review'}
              </span>
            </button>
          ))}
          {data && (offset > 0 || data.eligible > 25) && (
            <div className="between pad">
              <Button disabled={!offset} onClick={() => skip(offset - 25)}>
                Previous
              </Button>
              <Button disabled={offset + 25 >= data.eligible} onClick={() => skip(offset + 25)}>
                Next
              </Button>
            </div>
          )}
        </Panel>
        {selected && (
          <Evidence
            key={selected.id}
            {...scope}
            symbol={{ module: selected.module, function: selected.function, entry: selected.entry }}
            gapId={selected.id}
          />
        )}
      </div>
    </div>
  )
}

function Cells({ row: r }: { row: Numbers }) {
  return (
    <>
      <td>{share(r.hit + r.partial, r.hit + r.partial + r.missed + r.unknown)}</td>
      <td>{r.hit}</td>
      <td>{r.partial}</td>
      <td>{r.missed}</td>
      <td>{r.unknown}</td>
      <td>{share(r.ways_seen, r.ways)}</td>
      <td>{r.to_review}</td>
    </>
  )
}
export function Explorer({ target, ...scope }: Props) {
  const [module, open] = useState(target?.module)
  const [symbol, pick] = useState<SymbolRef | undefined>(target)
  const [q, search] = useState('')
  const [cause, select] = useState('')
  const query = new URLSearchParams({ q, cause })
  const modules = useRead<ModuleRow[]>(module === undefined ? scope.base + '?' + query : null, scope.version)
  const functions = useRead<FunctionRow[]>(
    module === undefined ? null : scope.base + '/functions?' + new URLSearchParams({ q, cause, module }),
    scope.version,
  )
  const rows = module === undefined ? modules : functions
  return (
    <div className="stack">
      <div className="row">
        <input
          aria-label="Search modules"
          placeholder="Enter module or function"
          value={q}
          onChange={(e) => {
            search(e.target.value)
            pick(undefined)
          }}
        />
        <select
          aria-label="Filter reason"
          value={cause}
          onChange={(e) => {
            select(e.target.value)
            pick(undefined)
          }}
        >
          <option value="">All categories</option>
          <option value="REVIEW">Needs review</option>
          {ALL.map((k) => (
            <option key={k} value={k}>
              {CAUSES[k].title}
            </option>
          ))}
        </select>
      </div>
      <Notice>{rows.error}</Notice>
      <Panel
        title={module === undefined ? 'Modules' : module || 'Outside modules'}
        action={
          module !== undefined && (
            <Button
              variant="link"
              onClick={() => {
                open(undefined)
                pick(undefined)
              }}
            >
              All modules
            </Button>
          )
        }
      >
        {rows.data && !rows.data.length ? (
          <Empty>No matches</Empty>
        ) : (
          <Table
            columns={[
              module === undefined ? 'Module' : 'Function',
              'Reached',
              'Hit',
              'Partial',
              'Missed',
              'Unknown',
              'Branches',
              'Review',
            ]}
          >
            {module === undefined
              ? modules.data?.map((m) => (
                  <tr key={m.name}>
                    <td>
                      <button className="link" onClick={() => open(m.name)}>
                        {m.name || 'Outside modules'} · {m.functions}
                      </button>
                    </td>
                    <Cells row={m} />
                  </tr>
                ))
              : functions.data?.map((f) => (
                  <tr key={f.name + f.entry}>
                    <td>
                      <button
                        className="link mono"
                        onClick={() => pick({ module, function: f.name, entry: f.entry })}
                      >
                        {f.name || 'Outside functions'}
                      </button>
                    </td>
                    <Cells row={f} />
                  </tr>
                ))}
          </Table>
        )}
      </Panel>
      {symbol && <Evidence {...scope} symbol={symbol} />}
    </div>
  )
}
