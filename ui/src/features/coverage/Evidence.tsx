import { noun } from '../runs/metrics'
import { useState } from 'react'
import { Badge, Button, Empty, Input, Notice, Panel, Select, Toggle } from '../../components/ui'
import { api, type FunctionPart, type Gap, type Reached } from '../../lib/api'
import { useRead, useAction } from '../../lib/async'
import { CAUSES, CHOSEN } from '../../lib/causes'

export type SymbolRef = { module: string; function: string; entry: number }
type Scope = { base: string; version: number }
export function Evidence({
  base,
  version,
  symbol,
  gapId,
  busy,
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
  return (
    <Panel
      title={symbol.function || 'Outside functions'}
      action={
        <Button
          disabled={busy || pending}
          onClick={() => execute(() => api('POST', base + '/explain', { ...symbol, limit: 200 }))}
        >
          Explain function
        </Button>
      }
    >
      <div className="pad stack">
        <Notice>{error || parts.error || reached.error}</Notice>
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
        {parts.data?.map((part, i) => (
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
              {part.lines
                .filter((l) => !only || l.gap)
                .map((l) => (
                  <div
                    className={l.state}
                    key={l.line}
                    title={l.runs?.length ? 'Recordings ' + l.runs.join(', ') : undefined}
                  >
                    <span>{l.line}</span>
                    <code>{l.text}</code>
                    <small>
                      {l.state} {l.gap && l.gap !== 'Never ran' ? l.gap : ''}
                    </small>
                  </div>
                ))}
            </div>
            {part.gaps
              .filter((g) => !gapId || g.id === gapId)
              .map((g) => (
                <Decision key={g.id + '-' + g.finding?.id} gap={g} base={base} />
              ))}
          </div>
        ))}
        {!parts.data && !parts.error && <Empty>Loading source…</Empty>}
      </div>
    </Panel>
  )
}

function Decision({ gap, base }: { gap: Gap; base: string }) {
  const f = gap.finding,
    d = f?.detail
  const [category, choose] = useState<string>(f?.category ?? '')
  const [note, set] = useState(f?.author === 'person' ? f.summary : '')
  const { pending, error, execute } = useAction()
  function review(accept: boolean) {
    if (!f || (!accept && !confirm('Remove this explanation from the current coverage view?'))) return
    execute(() => api('POST', 'findings/' + f.id + '/review', { accept }))
  }
  return (
    <div className="decision stack">
      <div className="between">
        <h3>
          {gap.lines.length > 1 ? 'Lines' : 'Line'} {gap.lines.join(', ')} ·{' '}
          {CAUSES[f?.category ?? 'OPEN'].title}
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
              {CAUSES[a.category].title} · {a.why_less_likely}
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
