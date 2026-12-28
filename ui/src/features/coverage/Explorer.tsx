import { useState } from 'react'
import { Button, Empty, Notice, Panel, SortTable, type Column } from '../../components/ui'
import { type Gap, type GapPlaces, type ModuleRow, type FunctionRow, type Numbers } from '../../lib/api'
import { useRead } from '../../lib/async'
import { ALL, CAUSES, mainCause } from '../../lib/causes'
import { count, noun } from '../runs/metrics'
import { share } from '../../lib/run'
import type { Target } from '../../app/navigation'
import { CategoryBar, MainCause, Swatch } from './Categories'
import { Evidence, type SymbolRef, type Tests } from './Evidence'
import { PlacePicker } from './PlacePicker'

type Scope = { base: string; version: number; busy: boolean; tests: Tests }
/** target: what a link from another page points to. */
type Props = Scope & { target?: Target }

type QueueRow = Gap & SymbolRef & { importance: number | null }
export function Queue({ target, summary, ...scope }: Props & { summary: Numbers }) {
  const [offset, skip] = useState(0)
  const [filter, choose] = useState('')
  const [place, find] = useState('')
  const [id, pick] = useState(target?.gap ?? '')
  const query = new URLSearchParams({
    priority: 'true',
    offset: String(offset),
    limit: '25',
    review: String(filter === 'review'),
    unexplained: String(filter === 'open'),
  })
  const { data, error } = useRead<{ eligible: number; gaps: QueueRow[] }>(
    scope.base + '/gaps?' + query + (place && '&' + place),
    scope.version,
  )
  const places = useRead<GapPlaces>(scope.base + '/gaps/places', scope.version)
  // The gap of a link can be on another page of the queue.
  const linked = target?.gap === id ? target : undefined
  const selected = data?.gaps.find((g) => g.id === id) ?? (linked && { ...linked, id }) ?? data?.gaps[0]
  const nothing = summary.gaps
    ? 'No gaps in this selection.'
    : summary.unknown
      ? 'No gaps yet. A line that did not run is a gap only after a complete recording.'
      : 'No gaps. All lines ran.'
  return (
    <div className="stack">
      <div className="row">
        <PlacePicker
          places={places.data}
          value={place}
          pick={(query) => {
            find(query)
            skip(0)
            pick('')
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
      <Notice>{error || places.error}</Notice>
      <div className="split queue">
        <Panel title="Review queue" action={<small>{noun(data?.eligible ?? 0, 'gap')}</small>}>
          {data && !data.gaps.length && <Empty>{nothing}</Empty>}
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
              <span className="key">
                <Swatch mark={g.finding?.category ?? 'OPEN'} />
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

const total = (r: Numbers) => r.hit + r.partial + r.missed + r.unknown
const ratio = (part: number, whole: number) => (whole ? part / whole : null)
/** The columns after the name. Cells shows them in the same order. */
const figures: Column<Numbers>[] = [
  {
    title: 'Main reason',
    by: (r) => {
      const main = mainCause(r.causes)
      return main && CAUSES[main.cause].title
    },
  },
  { title: 'Lines', by: total },
  { title: 'Reached', by: (r) => ratio(r.hit + r.partial, total(r)) },
  { title: 'Hit', by: (r) => r.hit },
  { title: 'Partial', by: (r) => r.partial },
  { title: 'Missed', by: (r) => r.missed },
  { title: 'Unknown', by: (r) => r.unknown },
  { title: 'Branches', by: (r) => ratio(r.ways_seen, r.ways) },
  { title: 'Review', by: (r) => r.to_review },
]
function Cells({ row: r, name }: { row: Numbers; name: string }) {
  return (
    <>
      <td>
        <MainCause causes={r.causes} />
      </td>
      <td className="mini">
        <div>
          <CategoryBar row={r} label={'Lines of ' + name} />
          {count(total(r))}
        </div>
      </td>
      <td>{share(r.hit + r.partial, total(r))}</td>
      <td>{r.hit}</td>
      <td>{r.partial}</td>
      <td>{r.missed}</td>
      <td>{r.unknown}</td>
      <td>{share(r.ways_seen, r.ways)}</td>
      <td>{r.to_review}</td>
    </>
  )
}
/** cause: the category that the lists are filtered by. */
export function Explorer({
  target,
  cause,
  select,
  ...scope
}: Props & { cause: string; select: (cause: string) => void }) {
  const [module, open] = useState(target?.module)
  const [symbol, pick] = useState<SymbolRef | undefined>(target)
  const [q, search] = useState('')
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
          <SortTable<ModuleRow | FunctionRow>
            columns={[{ title: module === undefined ? 'Module' : 'Function', by: (r) => r.name }, ...figures]}
            rows={rows.data ?? []}
          >
            {(r) => (
              <tr
                key={'entry' in r ? r.name + r.entry : r.name}
                data-cause={mainCause(r.causes)?.cause ?? 'RAN'}
              >
                <td>
                  {'entry' in r ? (
                    <button
                      className="link mono"
                      onClick={() => pick({ module: module ?? '', function: r.name, entry: r.entry })}
                    >
                      {r.name || 'Outside functions'}
                    </button>
                  ) : (
                    <button className="link" onClick={() => open(r.name)}>
                      {r.name || 'Outside modules'} · {r.functions}
                    </button>
                  )}
                </td>
                <Cells
                  row={r}
                  name={r.name || ('entry' in r ? 'code outside functions' : 'code outside modules')}
                />
              </tr>
            )}
          </SortTable>
        )}
      </Panel>
      {symbol && <Evidence {...scope} symbol={symbol} />}
    </div>
  )
}
