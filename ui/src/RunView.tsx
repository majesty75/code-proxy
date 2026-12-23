import { useEffect, useRef, useState } from 'react'
import { api, STATUS, type Run, type RunEvent, type Step, type Used } from './api'
import { Icon } from './Icon'
import { bytes, duration, fileName, livePhase, phases, type Phase } from './run'
import { PARTS, PHASE_ICONS, PHASES_NOT_CONNECTED, STEPS } from './harness'
import { HarnessMap } from './HarnessMap'

export function RunView({ steps, run, events, onCoverage }: { steps: Step[]; run: Run; events: RunEvent[]; onCoverage: () => void }) {
  /** What the lower half shows: a phase, a part, or by default the live phase. */
  const [pinned, setPinned] = useState<{ phase?: string; part?: string }>({})
  const all = phases(steps, run, events)
  const live = livePhase(all)
  const shown = all.find((p) => p.name === pinned.phase) ?? live
  const step = live.steps.find((s) => !['idle', 'done'].includes(s.status))
  const part = pinned.part ? PARTS[pinned.part] : null

  return (
    <div className="run-view">
      <Facts used={run.inputs} />
      <Results run={run} />
      <ol className="phases" aria-label="Phases">
        {all.map((p) => (
          <li key={p.name} className={p.status}>
            <button aria-pressed={!part && p === shown} onClick={() => setPinned(p === live ? {} : { phase: p.name })}>
              <span className="phase-icon">
                <Icon size={15} name={p.status === 'done' ? 'check' : p.status === 'failed' ? 'cross' : PHASE_ICONS[p.name]} />
              </span>
              <span className="phase-name">{p.name}</span>
              <span className="phase-note">{note(p, run)}</span>
            </button>
          </li>
        ))}
      </ol>

      <p className={`now ${run.status}`} aria-live="polite">
        <b>{step ? step.title : STATUS[run.status]}</b> {says(run, step?.id)}
        {run.result.coverage && <> <button className="link" onClick={onCoverage}>Show coverage</button></>}
      </p>
      <HarnessMap
        phases={all}
        simulated={run.simulated}
        core={run.inputs.core}
        exportFormat={format(run.inputs)}
        selected={pinned.part ?? ''}
        onSelect={(id) => setPinned(id ? { part: id } : {})}
      />

      <div className="details">
        {part ? (
          <div className="about">
            <h3>{part.title}</h3>
            <p>{part.about}</p>
            <button className="link" onClick={() => setPinned({})}>Back to the {run.status === 'running' ? 'live phase' : 'run'}</button>
          </div>
        ) : (
          <div className="about">
            <h3>{shown.name}</h3>
            <ol className="steps" aria-label="Steps">
              {shown.steps.map((s) => (
                <li key={s.id} className={s.status}>
                  {s.status === 'active' ? <i className="spinner" /> : <i className={`dot ${s.status}`} />}
                  <span>{s.title}</span>
                  {s.seconds !== null && <time>{duration(s.seconds)}</time>}
                </li>
              ))}
            </ol>
          </div>
        )}
        <div className="output">
          <Log key={pinned.part ?? shown.name} events={part ? events.filter((e) => e.node === pinned.part) : shown.events} />
          <Files run={run} />
        </div>
      </div>
    </div>
  )
}

function note(p: Phase, run: Run) {
  if (p.status === 'idle' && !run.simulated && PHASES_NOT_CONNECTED.includes(p.name)) return 'Not connected yet'
  if (p.status === 'idle') return run.status === 'running' ? 'Waiting' : 'Not run'
  if (p.status === 'active') return p.steps.length === 1 ? 'Running' : `Step ${p.steps.filter((s) => s.status === 'done').length + 1} of ${p.steps.length}`
  if (p.status === 'done') return duration(p.steps.reduce((sum, s) => sum + (s.seconds ?? 0), 0))
  return p.status === 'failed' ? 'Failed' : 'Stopped'
}

function says(run: Run, step?: string) {
  if (run.status !== 'running' || !step) return run.message
  const { says, real } = STEPS[step]
  return ((!run.simulated && real) || says).replace('{core}', run.inputs.core)
}

const format = (used: Used) => (used.export_format === 'json' ? 'XML and JSON' : 'XML')

function Facts({ used }: { used: Used }) {
  const facts = [
    ['Core', used.core],
    ['AXF', used.axf],
    ['Driver', used.driver && fileName(used.driver)],
    ['Tester', used.tester && fileName(used.tester)],
    ['ADB device', used.device],
    ['CMM script', used.cmm && fileName(used.cmm)],
    ['Export', used.export_format && format(used)],
  ].filter(([, value]) => value)
  return <dl className="facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
}

const count = (n: number | null | undefined) => n?.toLocaleString('en') ?? 'unknown'

/** The numbers that say whether the recording is good. */
function Results({ run }: { run: Run }) {
  const { burst, test, trace, records, deadline } = run.result
  const facts = [
    ['Burst check', burst && [`${count(burst.records)} records`,
      burst.flow_errors !== undefined && `${count(burst.flow_errors)} flow errors`,
      burst.fifo_overflows !== undefined && `${count(burst.fifo_overflows)} FIFO overflows`,
      burst.source_checked !== undefined && `source found for ${burst.source_seen} of ${burst.source_checked} addresses`].filter(Boolean).join(', ')],
    ['Test', test && (test.ended === 'finished' ? `exit code ${count(test.exit_code)}, ${count(test.passed)} lines PASSED, ${count(test.failed)} FAILED`
      : { stopped: 'stopped', timeout: 'timed out', lost: 'connection lost' }[test.ended])],
    ['Recording', records !== undefined && [`${count(records)} records`,
      trace && `${count(trace.flow_errors)} flow errors`, trace && `${count(trace.fifo_overflows)} FIFO overflows`].filter(Boolean).join(', ')],
  ].filter((f): f is [string, string] => Boolean(f[1]))
  const counting = run.status === 'running' && deadline
  if (!facts.length && !counting) return null
  return (
    <dl className="facts results">
      {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      {counting && <div><dt>Time left</dt><dd><TimeLeft until={deadline} /></dd></div>}
    </dl>
  )
}

function TimeLeft({ until }: { until: number }) {
  const [, tick] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(timer)
  }, [])
  return <>{duration(until - Date.now() / 1000)}</>
}

function Files({ run }: { run: Run }) {
  const [error, setError] = useState('')
  const { folder, files } = run.result
  if (!folder || !files?.length) return null
  return (
    <section className="saved" aria-label="Saved files">
      <h3>Saved files <button className="link" onClick={() => { setError(''); api('POST', `runs/${run.id}/open`).catch((e: Error) => setError(e.message)) }}>Open folder</button></h3>
      {error && <p className="problem">{error}</p>}
      <p className="path">{folder}</p>
      <ul>{files.map((f) => <li key={f.name}>{f.name} <span>{bytes(f.size)}</span></li>)}</ul>
    </section>
  )
}

const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour12: false })

function Log({ events }: { events: RunEvent[] }) {
  const list = useRef<HTMLOListElement>(null)
  const follow = useRef(true)
  const top = useRef(0)
  const lines = events.filter((e) => e.kind === 'log' || e.kind === 'failed')
  useEffect(() => {
    if (follow.current && list.current) list.current.scrollTop = list.current.scrollHeight
  }, [lines.length])
  return (
    <ol className="log" ref={list} tabIndex={0} aria-label="Output" onScroll={(e) => {
      // Lines can arrive between our own scrolling and this event, so only scrolling up means that the user reads back.
      const el = e.currentTarget
      if (el.scrollHeight - el.scrollTop - el.clientHeight < 24) follow.current = true
      else if (el.scrollTop < top.current) follow.current = false
      top.current = el.scrollTop
    }}>
      {lines.map((e) => (
        <li key={e.id} className={e.kind === 'failed' ? 'failed' : undefined}>
          <time>{clock(e.ts)}</time>
          <span>{e.kind === 'failed' ? 'Result' : PARTS[e.node]?.title ?? e.node}</span>
          <span>{e.text}</span>
        </li>
      ))}
      {lines.length === 0 && <li className="none">No output yet</li>}
    </ol>
  )
}
