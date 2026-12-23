import { AreaChart } from '../../components/charts'
import { compact } from '../../components/charts/scale'
import { Badge, Empty, Metric, Panel, Table } from '../../components/ui'
import type { Run, RunEvent, Sample } from '../../lib/api'
import { duration, fileName } from '../../lib/run'
import { EventLog } from './EventLog'
import { count, throughput } from './metrics'
import { POWERVIEW } from './PowerViewState'

type Props = { run: Run; events: RunEvent[]; samples: Sample[]; now: number }
const known = (n: number | null | undefined) => (n == null ? '—' : count(n))

/** What TRACE32, PowerTrace and the board do during a run, or did. */
export function Trace({ run: r, events, samples, now }: Props) {
  const { burst, trace, records, verdict, limits } = r.result
  const running = r.status === 'running'
  const step = events.findLast((e) => e.kind === 'start')?.step
  const recording = running && step === 'record'
  const points = throughput(samples)
  const last = samples.at(-1)
  const average = last && last.t > 0 ? last.records / last.t : null
  return (
    <div className="stack">
      <div className="metrics">
        <Metric
          label={recording ? 'Throughput now' : 'Average throughput'}
          value={
            recording
              ? points.length
                ? compact(points.at(-1)!.value) + '/s'
                : '—'
              : average === null
                ? '—'
                : compact(average) + '/s'
          }
          detail="Trace records per second"
        />
        <Metric
          label="Trace records"
          value={known(records ?? last?.records)}
          detail={'Burst check · ' + known(burst?.records)}
        />
        <Metric
          label="Flow errors"
          value={known(trace?.flow_errors)}
          detail={'Burst check · ' + known(burst?.flow_errors)}
        />
        <Metric
          label="FIFO overflows"
          value={known(trace?.fifo_overflows)}
          detail={'Burst check · ' + known(burst?.fifo_overflows)}
        />
      </div>
      <div className="split monitor">
        <Panel
          title="Trace throughput"
          action={
            <Badge tone={r.simulated ? 'warn' : recording ? 'running' : ''}>
              {r.simulated ? 'Simulated' : recording ? 'Live' : verdict ? 'Recorded' : 'Not recording'}
            </Badge>
          }
        >
          {points.length > 1 ? (
            <div className="chart">
              <AreaChart
                points={points}
                format={(n) => compact(n)}
                axis={(p) => duration(p.at)}
                label={
                  'Trace records per second over ' +
                  duration(points.at(-1)!.at) +
                  '. Highest ' +
                  compact(Math.max(...points.map((p) => p.value))) +
                  '.'
                }
              />
              <details>
                <summary>Show data</summary>
                <Table columns={['Time', 'Records per second', 'Records', 'Passed', 'Failed']}>
                  {points.map((p) => {
                    const sample = samples.find((s) => s.t === p.at)!
                    return (
                      <tr key={p.at}>
                        <td>{duration(p.at)}</td>
                        <td>{count(Math.round(p.value))}</td>
                        <td>{count(sample.records)}</td>
                        <td>{sample.passed}</td>
                        <td>{sample.failed}</td>
                      </tr>
                    )
                  })}
                </Table>
              </details>
            </div>
          ) : (
            <Empty>
              {recording
                ? 'Waiting for the first samples…'
                : running
                  ? 'The chart starts with the recording.'
                  : 'This run has no throughput samples.'}
            </Empty>
          )}
        </Panel>
        <Bench run={r} step={step} last={last} now={now} />
      </div>
      {limits?.map((item) => (
        <p className="warn" key={item}>
          Only hits count · {item}
        </p>
      ))}
      <Panel title="Trace events">
        <EventLog
          compact
          events={events.filter((e) => ['powertrace', 'trace32', 'device'].includes(e.node))}
        />
      </Panel>
    </div>
  )
}

/** The hardware side: which board and files, and what the test has printed so far. */
function Bench({ run: r, step, last, now }: { run: Run; step?: string; last?: Sample; now: number }) {
  const { test, deadline, board_seconds: used, burst, powerview } = r.result
  const running = r.status === 'running'
  const counts = test ?? last
  const rows: [string, string | undefined][] = [
    ['Board', r.inputs.device || (r.simulated ? 'Simulated' : undefined)],
    ['Core', r.inputs.core],
    ['TRACE32', running && powerview ? POWERVIEW[powerview.state].title : undefined],
    ['Driver', r.inputs.driver],
    ['Tester', r.inputs.tester],
    ['AXF', r.inputs.axf],
    ['CMM script', fileName(r.inputs.cmm ?? '')],
    ['Source seen', burst?.source_checked ? burst.source_seen + ' of ' + burst.source_checked : undefined],
    ['Board time', used ? duration(used) : running ? duration(now - r.created) + ' so far' : undefined],
    ['Time left', running && deadline ? duration(deadline - now) : undefined],
  ]
  return (
    <Panel
      title="Test bench"
      action={
        <Badge tone={running ? 'running' : ''}>
          {!running ? 'Released' : step === 'record' ? 'Testing' : 'In use'}
        </Badge>
      }
    >
      <div className="pad stack">
        <div className="between">
          <div>
            <small>Passed</small>
            <h3>{known(counts?.passed)}</h3>
          </div>
          <div>
            <small>Failed</small>
            <h3 className={counts?.failed ? 'bad' : ''}>{known(counts?.failed)}</h3>
          </div>
          <div>
            <small>Exit code</small>
            <h3>{test ? (test.exit_code ?? 'Unknown') : '—'}</h3>
          </div>
        </div>
        <dl className="facts">
          {rows.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value || '—'}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Panel>
  )
}
