import { Sparkles } from 'lucide-react'
import { Badge, Button, Empty, Metric, Panel, Table } from '../../components/ui'
import { StackedBar } from '../../components/charts'
import type { Baseline, EvidenceRow, Run } from '../../lib/api'
import { viewFilter, type Navigate } from '../../app/navigation'
import { CAUSES } from '../../lib/causes'
import { fileName, share } from '../../lib/run'
import { count, effort, noun, outcome, tokens } from './metrics'

type Props = { run: Run; baseline: Baseline; reviewed: number; go: Navigate }

export function Summary({ run: r, baseline, reviewed, go }: Props) {
  const { summary, narrative, coverage: c, closures, gaps, usage } = r.result
  if (!summary)
    return <Empty>{r.status === 'running' ? 'The summary follows at the end of the run.' : r.message}</Empty>
  const hours = effort(baseline, reviewed)
  const evidence = summary.evidence ?? []
  return (
    <div className="stack">
      <Findings run={r} />
      <div className="metrics">
        <Metric
          label="Coverage of this core"
          value={c?.total ? share(c.after ?? 0, c.total) : '—'}
          detail={c ? '+' + noun(c.new, 'line') + ' in this run' : 'No coverage was added'}
        />
        <Metric
          label="Gaps closed"
          value={closures?.closed ?? '—'}
          detail={
            closures
              ? closures.partly + ' partly reached · ' + closures.critical + ' of high importance'
              : 'No earlier gaps to compare'
          }
        />
        <Metric
          label="Est. effort saved"
          value={hours === null ? '—' : hours.toFixed(2) + ' h'}
          detail={noun(reviewed, 'reviewed gap')}
        />
        <Metric
          label="Model tokens"
          value={tokens(usage)}
          detail={narrative ? 'With the summary agent' : 'Calculated summary, no tokens'}
        />
      </div>
      <div className="split halves">
        <Panel title="Coverage before and after" action={r.simulated && <Badge tone="warn">Simulated</Badge>}>
          <Before run={r} />
        </Panel>
        <Validation run={r} />
      </div>
      <Panel
        title="Findings and evidence"
        action={
          <Button variant="link" onClick={() => go('review', r.inputs.core)}>
            Gap review
          </Button>
        }
      >
        {evidence.length ? (
          evidence.map((row) => (
            <Evidence
              key={row.id}
              row={row}
              text={narrative?.findings.find((f) => f.evidence === row.id)?.text}
              open={
                r.simulated
                  ? undefined
                  : () => go(row.kind === 'open' ? 'review' : 'coverage', viewFilter(r.inputs.core, row))
              }
            />
          ))
        ) : (
          <Empty>This run reached no known gap and left none that is ranked.</Empty>
        )}
      </Panel>
      <Panel title="Remaining gaps" action={gaps && <small>{noun(gaps.total, 'gap')} on this core</small>}>
        {gaps?.categories.length ? (
          <Table columns={['Category', 'Gaps', 'Lines', 'Importance', 'Next step']}>
            {gaps.categories.map((row) => (
              <tr key={row.category}>
                <td>{CAUSES[row.category].title}</td>
                <td>{count(row.gaps)}</td>
                <td>{count(row.lines)}</td>
                <td>{row.importance === null ? 'Not rated' : row.importance + ' / 100'}</td>
                <td>{CAUSES[row.category].next}</td>
              </tr>
            ))}
          </Table>
        ) : (
          <Empty>{gaps ? 'No gaps are left on this core.' : 'This run has no gap breakdown.'}</Empty>
        )}
      </Panel>
    </div>
  )
}

/** The words of the summary agent when there are any, otherwise the calculated text. */
function Findings({ run: r }: { run: Run }) {
  const { summary, narrative, narrative_note: note } = r.result
  if (!summary) return null
  return (
    <section className="findings">
      <Sparkles />
      <div className="stack">
        <div className="between">
          <h2>{narrative ? 'What this run tells us' : 'Run findings'}</h2>
          <small>
            {narrative
              ? 'Summary agent · ' + narrative.model + ' · numbers calculated by the harness'
              : 'Calculated summary'}
          </small>
        </div>
        {narrative && <h3>{narrative.headline}</h3>}
        <p>{summary.outcome}</p>
        <p>{summary.change}</p>
        <p>
          <strong>Still at risk</strong>　{narrative?.risk ?? summary.risk}
        </p>
        <p>
          <strong>Next</strong>　{narrative?.next ?? summary.next}
        </p>
        {note && <small>{note}. The calculated text is shown.</small>}
      </div>
    </section>
  )
}

function Before({ run: r }: { run: Run }) {
  const c = r.result.coverage
  if (!c?.total) return <Empty>This run has no comparison.</Empty>
  const [before, after] = [c.before ?? 0, c.after ?? 0]
  return (
    <div className="pad stack">
      <div className="row">
        <h2>
          {share(before, c.total)} → {share(after, c.total)}
        </h2>
        <span className="ok">+{noun(c.new, 'line')}</span>
      </div>
      <StackedBar
        label="Lines of this core"
        format={count}
        segments={[
          { label: 'Reached before', value: before, series: 1 },
          { label: 'New in this run', value: c.new, series: 2 },
          { label: 'Not reached', value: c.total - after, series: 'rest' },
        ]}
      />
      <small>
        This run reached {noun(c.hits, 'line')} in all. The comparison covers all recordings of core{' '}
        {r.inputs.core} before it.
      </small>
    </div>
  )
}

function Validation({ run: r }: { run: Run }) {
  const { trace, test, verdict, limits, records } = r.result
  const errors =
    trace && (trace.flow_errors === null ? null : trace.flow_errors + (trace.fifo_overflows ?? 0))
  const rows: { name: string; state: 'ok' | 'bad' | 'warn' | ''; text: string }[] = [
    {
      name: 'Trace',
      state: errors == null ? '' : errors ? 'bad' : 'ok',
      text:
        errors == null
          ? 'Not checked'
          : trace!.flow_errors + ' flow errors · ' + (trace!.fifo_overflows ?? '—') + ' overflows',
    },
    {
      name: 'Test checks',
      state: !test ? '' : outcome(r) === 'Passed' ? 'ok' : outcome(r) === 'Test failed' ? 'bad' : 'warn',
      text: test
        ? test.passed + ' passed · ' + test.failed + ' failed · exit ' + (test.exit_code ?? 'unknown')
        : 'No result',
    },
    {
      name: 'Use of the coverage',
      state: verdict === 'accept' ? 'ok' : verdict === 'hits_only' ? 'warn' : verdict ? 'bad' : '',
      text:
        verdict === 'accept'
          ? 'Hits and misses count'
          : verdict === 'hits_only'
            ? 'Only hits count · ' + (limits ?? []).join(', ')
            : verdict
              ? 'Not merged'
              : 'Not decided',
    },
    { name: 'Records', state: records ? 'ok' : '', text: records ? count(records) : 'None' },
  ]
  const label = { ok: 'Good', bad: 'Problem', warn: 'Limited', '': 'Unknown' }
  return (
    <Panel title="Run validation">
      <Table columns={['Check', 'State', 'Observation']}>
        {rows.map((row) => (
          <tr key={row.name}>
            <td>{row.name}</td>
            <td>
              <Badge tone={row.state}>{label[row.state]}</Badge>
            </td>
            <td>{row.text}</td>
          </tr>
        ))}
      </Table>
    </Panel>
  )
}

function Evidence({ row, text, open }: { row: EvidenceRow; text?: string; open?: () => void }) {
  const [first, last] = [row.lines[0], row.lines.at(-1)]
  return (
    <article className="evidence">
      <Badge tone={row.kind === 'reached' ? 'ok' : 'warn'}>
        {row.id} · {row.kind === 'open' ? 'Open' : row.closed ? 'Closed' : 'Partly reached'}
      </Badge>
      <div className="stack">
        <div className="between">
          <code>{row.function || row.module}</code>
          <small>
            {CAUSES[row.category].title}
            {row.importance !== null && ' · importance ' + row.importance}
            {row.confidence && ' · ' + row.confidence + ' confidence'}
            {row.to_review && ' · needs review'}
          </small>
        </div>
        <p>{text ?? row.text}</p>
        {text && <small>{row.text}</small>}
        <div className="between">
          <small>
            {fileName(row.file)}, {first === last ? 'line ' + first : 'lines ' + first + ' to ' + last}
          </small>
          {open ? (
            <Button variant="link" onClick={open}>
              Open evidence
            </Button>
          ) : (
            <small>Simulated, without source</small>
          )}
        </div>
      </div>
    </article>
  )
}
