import { noun } from '../runs/metrics'
import { useState } from 'react'
import { Badge, Button, Empty, Input, Notice, Panel, Select, Toggle } from '../../components/ui'
import { api, type Cause, type FunctionPart, type Gap, type Reached, type TestProposal } from '../../lib/api'
import { useRead, useAction } from '../../lib/async'
import { CAUSES, CHOSEN, TESTABLE } from '../../lib/causes'
import type { LoopTarget } from '../tests/LoopDialog'
import { over, proposalFor, status } from '../tests/proposals'
import { CategoryBar, CategoryLegend, Swatch } from './Categories'

export type SymbolRef = { module: string; function: string; entry: number }
/** The test writer: the proposals of this view, and how to open one or ask for one. */
export type Tests = {
  proposals: TestProposal[]
  open: (id: number) => void
  propose: (gap: string) => Promise<void>
  /** Asks for a confirmation first. */
  loop: (gap: LoopTarget) => void
}
type Scope = { base: string; version: number; tests: Tests }
type Line = FunctionPart['lines'][number]
/** The lines of a function per state and category. */
function tally(parts: FunctionPart[]) {
  const found = { hit: 0, partial: 0, causes: {} as Partial<Record<Cause, number>> }
  for (const l of parts.flatMap((p) => p.lines)) {
    if (l.state === 'hit' || l.state === 'partial') found[l.state]++
    else if (l.cause) found.causes[l.cause] = (found.causes[l.cause] ?? 0) + 1
  }
  return found
}

function SourceLine({ line: l, gaps }: { line: Line; gaps: Gap[] }) {
  const why = l.cause && gaps.find((g) => g.lines.includes(l.line))?.finding?.summary
  const hint = [why || (l.cause && l.gap), l.runs?.length && 'Recordings ' + l.runs.join(', ')]
  const mark = l.cause || (l.state === 'hit' ? 'RAN' : l.state === 'partial' ? 'PARTLY' : undefined)
  return (
    <div className={l.state} data-cause={mark} title={hint.filter(Boolean).join('\n') || undefined}>
      <span>{l.line}</span>
      <code>{l.text}</code>
      <small>
        {l.cause && l.state === 'missed'
          ? CAUSES[l.cause].title
          : [l.state, l.gap].filter(Boolean).join(' · ')}
      </small>
    </div>
  )
}

export function Evidence({
  base,
  version,
  symbol,
  gapId,
  busy,
  tests,
}: { symbol: SymbolRef; gapId?: string; busy: boolean } & Scope) {
  const [only, filter] = useState(false)
  const query = new URLSearchParams({
    module: symbol.module,
    function: symbol.function,
    entry: String(symbol.entry),
  })
  const parts = useRead<FunctionPart[]>(base + '/lines?' + query, version)
  const reached = useRead<Reached[]>(base + '/recordings?' + query, version)
  const { pending, error, execute } = useAction()
  const gaps = parts.data?.flatMap((part) => part.gaps) ?? []
  const shown = only
    ? parts.data
        ?.map((part) => ({ ...part, lines: part.lines.filter((l) => l.gap) }))
        .filter((part) => part.lines.length)
    : parts.data
  const unknown = parts.data?.some((part) => part.lines.some((l) => l.state === 'unknown'))
  return (
    <Panel
      title={symbol.function || 'Outside functions'}
      action={
        <Button
          disabled={busy || pending || !gaps.some((g) => !g.finding)}
          onClick={() => execute(() => api('POST', base + '/explain', { ...symbol, limit: 200 }))}
        >
          Explain function
        </Button>
      }
    >
      <div className="pad stack">
        <Notice>{error || parts.error || reached.error}</Notice>
        {parts.data && !gaps.length && unknown && (
          <p className="sub">
            No gap to explain yet. A line that did not run is a gap only after a complete recording.
          </p>
        )}
        <div className="between">
          <details>
            <summary>{noun(reached.data?.length ?? 0, 'recording')} reached this function</summary>
            {reached.data?.map((r) => (
              <p key={r.id}>
                {r.name} · {r.core} · {r.lines} lines · {r.only} unique
              </p>
            ))}
          </details>
          <Toggle checked={only} onChange={filter}>
            Only gaps
          </Toggle>
        </div>
        {parts.data && (
          <>
            <CategoryBar row={tally(parts.data)} label="Lines of this function" />
            <CategoryLegend row={tally(parts.data)} />
          </>
        )}
        {shown?.map((part, i) => (
          <div className="stack" key={i}>
            <code>
              {!part.own && 'Inlined · '}
              {part.path || part.file}
            </code>
            {(!part.path || part.changed) && (
              <p className="warn">
                {part.changed ? 'Source does not match this build.' : 'Source file unavailable.'}
              </p>
            )}
            <div className="source scroll">
              {part.lines.map((l) => (
                <SourceLine key={l.line} line={l} gaps={part.gaps} />
              ))}
            </div>
            {part.gaps
              .filter((g) => !gapId || g.id === gapId)
              .map((g) => (
                <Decision
                  key={g.id + '-' + g.finding?.id}
                  gap={g}
                  base={base}
                  symbol={symbol}
                  tests={tests}
                />
              ))}
          </div>
        ))}
        {!parts.data && !parts.error && <Empty>Loading source…</Empty>}
      </div>
    </Panel>
  )
}

function Decision({
  gap,
  base,
  symbol,
  tests,
}: { gap: Gap; symbol: SymbolRef } & Pick<Scope, 'base' | 'tests'>) {
  const f = gap.finding,
    d = f?.detail
  const [category, choose] = useState<string>(f?.category ?? '')
  const [note, set] = useState(f?.author === 'person' ? f.summary : '')
  const { pending, error, execute } = useAction()
  const accepted = f && (f.author === 'person' || f.review === 'accepted')
  const proposal = proposalFor(tests.proposals, { ...symbol, lines: gap.lines })
  function review(accept: boolean) {
    if (!f || (!accept && !confirm('Remove this explanation from the current coverage view?'))) return
    execute(() => api('POST', 'findings/' + f.id + '/review', { accept }))
  }
  return (
    <div className="decision stack">
      <div className="between">
        <h3>
          <Swatch mark={f?.category ?? 'OPEN'} /> {gap.lines.length > 1 ? 'Lines' : 'Line'}{' '}
          {gap.lines.join(', ')} · {CAUSES[f?.category ?? 'OPEN'].title}
        </h3>
        {f && (
          <Badge>
            {f.author === 'agent'
              ? f.confidence + ' confidence · ' + (f.review || 'unreviewed')
              : 'Engineer decision'}
          </Badge>
        )}
      </div>
      {f && (
        <>
          <p>{f.summary}</p>
          {d?.controlling_condition && (
            <code>
              {d.controlling_condition.text}　{d.controlling_condition.file}:{d.controlling_condition.line}
            </code>
          )}
          {d?.evidence?.map((e, i) => (
            <p key={i}>
              {e.claim}　<code>{e.ref}</code>
            </p>
          ))}
          {d?.missing_evidence?.map((m, i) => (
            <p key={i}>Missing evidence · {m}</p>
          ))}
          {d?.alternatives?.map((a, i) => (
            <p key={i}>
              Less likely: {CAUSES[a.category].title} · {a.why_less_likely}
            </p>
          ))}
          <p>{d?.next_step || CAUSES[f.category].next}</p>
          <div className="row">
            {f.author === 'agent' && !f.review && (
              <Button disabled={pending} onClick={() => review(true)}>
                Accept
              </Button>
            )}
            <Button disabled={pending} variant="danger" onClick={() => review(false)}>
              {f.author === 'agent' ? 'Reject' : 'Remove decision'}
            </Button>
            {accepted && TESTABLE.includes(f.category) && (!proposal || over(proposal)) && (
              <>
                <Button disabled={pending} onClick={() => execute(() => tests.propose(gap.id))}>
                  Propose a test
                </Button>
                <Button
                  disabled={pending}
                  onClick={() => tests.loop({ ...symbol, lines: gap.lines, gap: gap.id })}
                >
                  Start test loop
                </Button>
              </>
            )}
            {proposal && (
              <Button variant="link" onClick={() => tests.open(proposal.id)}>
                Test proposal #{proposal.id} · {status(proposal).text}
              </Button>
            )}
          </div>
        </>
      )}
      <details open={!f}>
        <summary>{f ? 'Override category' : 'Assign a category'}</summary>
        <form
          className="stack pad"
          onSubmit={(e) => {
            e.preventDefault()
            execute(() => api('POST', base + '/gaps/' + gap.id, { category, note }))
          }}
        >
          <Select required label="Category" value={category} onChange={(e) => choose(e.target.value)}>
            <option value="">Select category</option>
            {CHOSEN.map((k) => (
              <option key={k} value={k}>
                {CAUSES[k].title}
              </option>
            ))}
          </Select>
          <Input label="Note" value={note} onChange={(e) => set(e.target.value)} />
          <Button type="submit" variant="primary" disabled={pending || !category}>
            Save decision
          </Button>
        </form>
      </details>
      <Notice>{error}</Notice>
    </div>
  )
}
