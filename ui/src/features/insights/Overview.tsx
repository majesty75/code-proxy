import { useState } from 'react'
import {
  Activity,
  ChartNoAxesColumn,
  ChevronRight,
  Clock,
  Layers,
  Sparkles,
  TriangleAlert,
} from 'lucide-react'
import { Button, Empty, Heading, Metric, Panel, Table } from '../../components/ui'
import { AreaChart } from '../../components/charts'
import { type Insights, type Project, type Run } from '../../lib/api'
import { share } from '../../lib/run'
import type { Navigate } from '../../app/navigation'
import { RunActions } from '../runs/History'
import { count, effort, failed, outcome, tokens, noun, runTokens } from '../runs/metrics'

type Props = { project: Project; runs: Run[]; data: Insights; go: Navigate }
function Plot({ data, go }: { data: Insights; go: Navigate }) {
  const [picked, pick] = useState<number>()
  const rows = data.trend
  if (!rows.length || !data.total)
    return (
      <Empty>
        No measurements yet.
        <Button variant="link" onClick={() => go('history')}>
          Open test runs
        </Button>
      </Empty>
    )
  const index = Math.min(picked ?? rows.length - 1, rows.length - 1)
  const current = rows[index]
  const name = (row: Insights['trend'][number]) => (row.run_id ? '#' + row.run_id : 'R' + row.id)
  return (
    <div className="chart">
      <AreaChart
        step
        max={100}
        selected={index}
        onSelect={pick}
        format={(value) => Math.round(value * 10) / 10 + '%'}
        axis={(p) => name(rows[p.at - 1])}
        label={`Cumulative coverage across ${rows.length} recordings. ${share(data.reached, data.total)} reached.`}
        points={rows.map((row, i) => ({
          at: i + 1,
          value: (100 * row.reached) / data.total,
          label: (row.run_id ? 'Run #' + row.run_id : 'Import ' + row.id) + ' · ' + row.core,
          detail: '+' + noun(row.new, 'line'),
        }))}
      />
      <div className="between">
        <select
          aria-label="Inspect recording"
          className="compact"
          value={index}
          onChange={(e) => pick(Number(e.target.value))}
        >
          {rows.map((r, i) => (
            <option key={r.id} value={i}>
              {r.run_id ? 'Run #' + r.run_id : 'Import ' + r.id} · {r.core}
            </option>
          ))}
        </select>
        <small>
          +{count(current.new)} lines　·　{share(current.reached, data.total)}
        </small>
        <Button
          variant="link"
          onClick={() => go(current.run_id ?? 'coverage', current.run_id ? undefined : current.core)}
        >
          Open
          <ChevronRight />
        </Button>
      </div>
    </div>
  )
}

function WindowTable({ runs, data }: { runs: Run[]; data: Insights }) {
  return (
    <Panel title="Run comparison">
      <Table columns={['Window', 'Runs', 'Test passes', 'Failures', 'New image lines', 'Metered tokens']}>
        {['Latest 30', 'Prior 30', 'All runs'].map((name, index) => {
          const rows = index === 2 ? runs : runs.slice(index * 30, index * 30 + 30)
          const ids = new Set(rows.map((r) => r.id))
          const trend = data.trend.filter((t) => t.run_id && ids.has(t.run_id))

          return (
            <tr key={name}>
              <td>{name}</td>
              <td>{rows.length}</td>
              <td>{rows.filter((r) => outcome(r) === 'Passed').length}</td>
              <td>{rows.filter(failed).length}</td>
              <td>{trend.length ? count(trend.reduce((n, t) => n + t.new, 0)) : '—'}</td>
              <td>{runTokens(rows)}</td>
            </tr>
          )
        })}
      </Table>
    </Panel>
  )
}

export function Overview({ project: p, runs, data: d, go }: Props) {
  const [full, toggle] = useState(false)
  const finished = runs.filter((r) => r.status !== 'running')
  // An import does not say how its test ended.
  const tested = finished.filter((r) => !r.inputs.imported)
  const pass = finished.filter((r) => outcome(r) === 'Passed').length
  const failures = finished.filter(failed)
  const cores = [...new Set([...Object.keys(p.settings.cores), ...runs.map((r) => r.inputs.core)])]
  const hours = effort(p.settings.baseline, d.quality.reviewed)
  const best = d.trend.reduce<Insights['trend'][number] | undefined>(
    (top, row) => (!top || row.new > top.new ? row : top),
    undefined,
  )
  const last = finished[0]
  const recent = new Set(finished.slice(0, 30).map((r) => r.id))
  const gains = d.trend.filter((t) => t.run_id && recent.has(t.run_id)).reduce((n, t) => n + t.new, 0)
  return (
    <>
      <Heading actions={<RunActions project={p} runs={runs} go={go} />}>Project summary</Heading>
      <div className="stack">
        <section className="findings">
          <Sparkles />
          <div className="stack">
            <div className="between">
              <div className="row">
                <h2>Project findings</h2>
                <small>{noun(runs.length, 'run')} · Calculated on this PC</small>
              </div>
              <Button variant="link" onClick={() => toggle(!full)}>
                {full ? 'Back to overview' : 'Full analysis'}
                <ChevronRight />
              </Button>
            </div>
            <p>
              {finished.length === 0
                ? 'No completed runs yet. '
                : finished.length === 1
                  ? 'Run #' + last.id + ' · ' + outcome(last) + '. '
                  : pass + ' of ' + noun(tested.length, 'run') + ' passed the test checks. '}
              {failures.length > 0 && noun(failures.length, 'attempt') + ' failed or ended unexpectedly. '}
              {d.total
                ? count(d.reached) + ' of ' + count(d.total) + ' lines in measured images have been reached. '
                : 'Record or import a test run to establish coverage.'}
              {gains > 0 &&
                'The latest ' +
                  noun(recent.size, 'run') +
                  ' added ' +
                  noun(gains, 'line') +
                  ' to the current inventory.'}
            </p>
            <p>
              {best && best.new > 0 && (
                <>
                  The largest gain came from{' '}
                  {best.run_id ? (
                    <button className="link" onClick={() => go(best.run_id!)}>
                      run #{best.run_id}
                    </button>
                  ) : (
                    'import ' + best.id
                  )}{' '}
                  on {best.core}, with {count(best.new)} new lines.{' '}
                </>
              )}
              {last && (
                <>
                  Latest attempt{' '}
                  <button className="link" onClick={() => go(last.id)}>
                    #{last.id}
                  </button>{' '}
                  · {last.result.summary?.risk || last.message}{' '}
                </>
              )}
              {d.missing.length > 0 && 'No recordings for ' + d.missing.join(', ') + '. '}
              {d.total > 0 &&
                (d.open || d.review
                  ? 'Unexplained gaps · ' + d.open + '. Pending reviews · ' + d.review + '.'
                  : 'No unexplained gaps or pending reviews in the measured images.')}
            </p>
          </div>
        </section>
        <div className="metrics">
          <Metric
            label={
              <>
                <Activity /> Test pass rate
              </>
            }
            value={share(pass, tested.length)}
            detail={pass + ' passed · ' + tested.length + ' ended'}
          />
          <Metric
            label={
              <>
                <ChartNoAxesColumn /> Measured coverage
              </>
            }
            value={share(d.reached, d.total)}
            detail={count(d.reached) + ' of ' + count(d.total) + ' lines'}
          />
          <Metric
            label={
              <>
                <Clock /> Est. effort saved
              </>
            }
            value={hours === null ? '—' : hours.toFixed(1) + ' h'}
            detail={
              <button className="link" onClick={() => go('impact')}>
                {hours === null ? 'Review baseline' : d.quality.reviewed + ' reviewed gaps'}
              </button>
            }
          />
          <Metric
            label={
              <>
                <Layers /> Model tokens
              </>
            }
            value={tokens(d.usage)}
            detail={
              d.usage.reported
                ? count(d.usage.input) + ' in · ' + count(d.usage.output) + ' out'
                : 'No metered sessions'
            }
          />
        </div>
        {full ? (
          <>
            <WindowTable runs={finished} data={d} />
            <Panel title="Latest evidence">
              <div className="stack pad">
                {!last && <p>No completed runs.</p>}
                {finished.slice(0, 5).map((r) => (
                  <div key={r.id}>
                    <button className="link" onClick={() => go(r.id)}>
                      #{r.id} · {r.inputs.core} · {outcome(r)}
                    </button>
                    <p>
                      {r.result.summary?.change ?? r.message} {r.result.summary?.next}
                    </p>
                  </div>
                ))}
              </div>
            </Panel>
          </>
        ) : (
          <div className="split">
            <Panel title="Cumulative coverage" action={<small className="accent">●　Reached</small>}>
              <Plot data={d} go={go} />
            </Panel>
            <Panel
              title="Runs by core"
              action={
                <Button variant="link" onClick={() => go('history')}>
                  {noun(runs.length, 'run')}
                  <ChevronRight />
                </Button>
              }
            >
              {!cores.length ? (
                <Empty>
                  <Button onClick={() => go('setup')}>Add project cores</Button>
                </Empty>
              ) : (
                <Table columns={['Core', 'Runs', 'Failed', 'New lines', 'Tokens']}>
                  {cores.map((core) => {
                    const rows = runs.filter((r) => r.inputs.core === core)
                    const measurements = d.trend.filter((t) => t.core === core && t.run_id)

                    return (
                      <tr key={core}>
                        <td>
                          <button className="mono link" onClick={() => go('history', 'core-' + core)}>
                            {core}
                          </button>
                        </td>
                        <td>{rows.length}</td>
                        <td>{rows.filter(failed).length}</td>
                        <td>
                          {measurements.length
                            ? '+' + count(measurements.reduce((n, t) => n + t.new, 0))
                            : '—'}
                        </td>
                        <td>{runTokens(rows)}</td>
                      </tr>
                    )
                  })}
                </Table>
              )}
            </Panel>
          </div>
        )}
        <Panel
          title="Follow-up"
          action={
            <Button variant="link" onClick={() => go('history')}>
              View run history
              <ChevronRight />
            </Button>
          }
        >
          {failures.length > 0 && (
            <div className="follow">
              <span className="row">
                <TriangleAlert className="warn" />
                Investigate failures
              </span>
              <p>
                {noun(failures.length, 'failed or interrupted attempt')}. Latest #{failures[0].id}.
              </p>
              <Button variant="link" onClick={() => go('history', 'failed')}>
                Show failures
              </Button>
            </div>
          )}
          {d.total > 0 && (
            <div className="follow">
              <span>Review coverage</span>
              <p>
                {noun(d.review, 'pending review')} · {noun(d.open, 'unexplained gap')}
              </p>
              <Button variant="link" onClick={() => go('review')}>
                Gap review
              </Button>
            </div>
          )}
          {(!d.total || d.missing.length > 0) && (
            <div className="follow">
              <span>Capture baseline</span>
              <p>{d.missing.join(', ') || 'Set up a project core and image.'}</p>
              <Button variant="link" onClick={() => go('setup')}>
                Check setup
              </Button>
            </div>
          )}
        </Panel>
      </div>
    </>
  )
}
