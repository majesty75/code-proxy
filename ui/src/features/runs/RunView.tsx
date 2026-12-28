import { useEffect, useState } from 'react'
import { Check, Cpu, Plus, Square, Terminal, Trash2 } from 'lucide-react'
import { Badge, Button, Heading, Notice, Panel, Tabs } from '../../components/ui'
import {
  api,
  type Baseline,
  type Job,
  type Rates,
  type Run,
  type RunEvent,
  type Sample,
  type Step,
} from '../../lib/api'
import { duration, phases, type Phase } from '../../lib/run'
import { useAction } from '../../lib/async'
import type { Navigate } from '../../app/navigation'
import { Artifacts } from './Artifacts'
import { DeleteRuns } from './DeleteRuns'
import { Effort } from './Effort'
import { EventLog } from './EventLog'
import { Graph } from './Graph'
import { failed, outcome } from './metrics'
import { PowerViewState } from './PowerViewState'
import { Summary } from './Summary'
import { Trace } from './Trace'

const tabs = ['Agent graph', 'Trace monitor', 'Console', 'Artifacts', 'Summary', 'Usage & effort'] as const
type Props = {
  baseline: Baseline
  rates: Rates
  /** Distinct gaps of this run that a person has reviewed. */
  reviewed: number
  run: Run
  events: RunEvent[]
  samples: Sample[]
  steps: Step[]
  go: Navigate
  job: Job | null
}

export function RunView({ run: r, steps, events, samples, go, job, baseline, rates, reviewed }: Props) {
  const [tab, select] = useState<(typeof tabs)[number]>('Agent graph')
  const { pending, execute, error } = useAction()
  const [now, tick] = useState(() => Date.now() / 1000)
  const [deleting, ask] = useState(false)
  const running = r.status === 'running'
  useEffect(() => {
    if (!running) return
    const t = setInterval(() => tick(Date.now() / 1000), 1000)
    return () => clearInterval(t)
  }, [running])
  const progress = phases(steps, r, events)
  const step = events.findLast((e) => e.kind === 'start')?.step
  const { deadline, test } = r.result
  // The recording goes on after the test, until TRACE32 has received all of it.
  const testing = step === 'record' && !test
  const [stopped, markStopped] = useState<string>()
  const phase = step + (test ? ' after the test' : '')
  function stop() {
    const loses = step === 'export' || (step === 'record' && test)
    if (!r.simulated && loses && !confirm('Stop export? Any unexported recording will be lost.')) return
    execute(async () => {
      await api('POST', 'runs/' + r.id + '/stop')
      markStopped(phase)
    })
  }
  return (
    <>
      <Heading
        tag={
          <>
            <Badge tone={failed(r) ? 'bad' : r.status}>{outcome(r)}</Badge>
            <code className="file-label" title={r.inputs.command}>
              <Terminal /> {r.inputs.command}
            </code>
          </>
        }
        actions={
          <>
            <span className="sub">
              <Cpu /> {r.inputs.core}　{duration((r.finished ?? now) - r.created)}{' '}
              {deadline && running ? ' · ' + duration(deadline - now) + ' left' : ''}
              {running && stopped === phase ? ' · Stopping…' : ''}
            </span>
            {running ? (
              <Button variant="danger" disabled={pending} onClick={stop}>
                <Square />
                {testing ? 'Stop recording' : 'Stop run'}
              </Button>
            ) : (
              <>
                <Button variant="danger" onClick={() => ask(true)}>
                  <Trash2 />
                  Delete run
                </Button>
                {r.inputs.proposal && (
                  <Button onClick={() => go('tests', String(r.inputs.proposal))}>
                    Test proposal #{r.inputs.proposal}
                  </Button>
                )}
                <Button onClick={() => go('new', String(r.id))}>
                  <Plus />
                  Use again
                </Button>
              </>
            )}
          </>
        }
      >
        Run #{r.id}
      </Heading>
      {deleting && <DeleteRuns runs={[r]} close={() => ask(false)} done={() => go('history')} />}
      <Notice>{error}</Notice>
      {r.status !== 'done' && !running && <Notice>{r.message}</Notice>}
      <Pipeline phases={progress} running={running} summarized={!!r.result.summary} />
      {running && <PowerViewState view={r.result.powerview} now={now} />}
      <Tabs items={tabs} label="Run details" value={tab} onChange={select} />
      {tab === 'Agent graph' && (
        <Graph
          run={r}
          events={events}
          job={job}
          go={go}
          progress={progress}
          consoleTab={() => select('Console')}
          openSummary={() => select('Summary')}
          log={<EventLog events={events} compact />}
        />
      )}
      {tab === 'Trace monitor' && <Trace run={r} events={events} samples={samples} now={now} />}
      {tab === 'Console' && (
        <Panel title="Console">
          <EventLog events={events} />
        </Panel>
      )}
      {tab === 'Artifacts' && <Artifacts run={r} />}
      {tab === 'Summary' && <Summary run={r} baseline={baseline} reviewed={reviewed} go={go} />}
      {tab === 'Usage & effort' && (
        <Effort run={r} baseline={baseline} rates={rates} reviewed={reviewed} go={go} />
      )}
    </>
  )
}

/** summarized: also a run that failed early has a calculated summary. */
function Pipeline({
  phases: all,
  running,
  summarized,
}: {
  phases: Phase[]
  running: boolean
  summarized: boolean
}) {
  function time(phase: Phase, idle: boolean) {
    const seconds = phase.steps.reduce((sum, s) => sum + (s.seconds ?? 0), 0)
    if (!seconds) return !running && idle ? 'Skipped' : ''
    return seconds < 1 ? '<1 s' : duration(seconds)
  }
  return (
    <ol className="pipeline" aria-label="Progress">
      {all.map((phase, i) => {
        const calculated = phase.name === 'Summary' && phase.status === 'idle' && summarized
        const state = calculated ? 'done' : phase.status
        return (
          <li key={phase.name} className={state}>
            <b>{state === 'done' ? <Check /> : state === 'failed' ? '×' : i + 1}</b>
            {phase.name}
            <small>{time(phase, state === 'idle')}</small>
          </li>
        )
      })}
    </ol>
  )
}
