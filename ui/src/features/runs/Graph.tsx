import { useState, type ReactNode } from 'react'
import { type LucideIcon, Database, GitFork, Search, ShieldCheck, Sparkles, Workflow } from 'lucide-react'
import type { Agent, Job, Run, RunEvent } from '../../lib/api'
import { doingNow, type Phase } from '../../lib/run'
import type { Navigate } from '../../app/navigation'
import { Badge, Button, Panel } from '../../components/ui'
import { byAgent, Composition } from './AgentUsage'
import { count, tokens } from './metrics'

type GraphProps = {
  run: Run
  events: RunEvent[]
  progress: Phase[]
  job: Job | null
  go: Navigate
  consoleTab: () => void
  openSummary: () => void
  log: ReactNode
}
export function Graph({ run: r, events, progress, job, go, consoleTab, openSummary, log }: GraphProps) {
  const [picked, select] = useState<number>()
  const { coverage, triage, summary } = r.result
  const { narrative, narrative_note: note } = r.result
  const used = byAgent(r.result)
  if (job && !r.result.agents?.triage) used.triage = job.usage
  const running = r.status === 'running'
  const origin = r.simulated ? 'Simulation' : r.inputs.imported ? 'Imported' : 'Local harness'
  const state = (index: number) => progress[index]?.status ?? 'idle'
  const summarizing = state(5) === 'active'
  const step = events.findLast((e) => e.kind === 'start')?.step
  const now = job?.state === 'running' && doingNow(job)
  const title = progress.flatMap((p) => p.steps).find((s) => s.id === step)?.title
  // agent: whose tokens belong to the node. The others never use a model.
  const nodes: { icon: LucideIcon; name: string; state: string; detail: string; agent?: Agent }[] = [
    {
      icon: GitFork,
      name: 'Orchestrator',
      state: running ? 'active' : r.status,
      detail: running ? (title ?? 'Starting') : r.status,
    },
    {
      icon: ShieldCheck,
      name: 'Coverage agent',
      state: state(3),
      detail: coverage ? '+' + count(coverage.new) + ' new lines' : r.result.verdict || state(3),
    },
    {
      icon: Workflow,
      name: 'Triage agent',
      agent: 'triage',
      state: state(4),
      detail: triage ? triage.done + ' / ' + triage.total + ' classified' : now || state(4),
    },
    {
      icon: Sparkles,
      name: 'Summary agent',
      agent: 'summary',
      state: summarizing ? 'active' : summary ? 'done' : state(5),
      detail: summarizing
        ? 'Writing the summary'
        : narrative
          ? 'Summary ready'
          : summary
            ? 'Calculated summary'
            : state(5),
    },
  ]
  // The node at work, or the summary once there is one.
  const working = [0, 3, 4, 5].findLastIndex((phase, i) => i > 0 && state(phase) === 'active')
  const index = picked ?? (working > 0 ? working : summary ? 3 : 0)
  const selected = nodes[index]
  function status(value: string) {
    return value === 'idle'
      ? running
        ? 'Waiting'
        : 'Skipped'
      : value === 'active'
        ? 'Running'
        : value === 'done'
          ? 'Completed'
          : value
  }
  function about() {
    if (index === 3) {
      if (narrative) return narrative.headline
      if (summary) return summary.change + (note ? ' ' + note + '.' : '')
      return 'Waiting for the end of the run.'
    }
    if (index === 2) return now || triage?.message || selected.detail
    if (index === 1)
      return coverage
        ? count(coverage.hits) + ' lines reached · ' + count(coverage.new) + ' new'
        : r.result.verdict || 'No measurement yet'
    return r.message || r.inputs.command
  }
  return (
    <div className="stack">
      <Panel className="graph">
        <div className="between">
          <small>{'Execution graph　·　' + origin}</small>
          <Badge>Run tokens　{tokens(r.result.usage ?? job?.usage)}</Badge>
        </div>
        <div className="nodes">
          {nodes.map(({ name, icon: Icon, state, detail, agent }, i) => (
            <button key={name} aria-pressed={index === i} onClick={() => select(i)}>
              <h3>
                <Icon className="accent" />　{name}
              </h3>
              <span className={'ellipsis ' + state}>{detail === state ? status(state) : detail}</span>
              <span className="between">
                <small>{agent ? 'Model' : 'This PC'}</small>
                <strong>{agent ? tokens(used[agent]) : '0'} tokens</strong>
              </span>
            </button>
          ))}
        </div>
        <div className="dependencies" aria-label="Shared services">
          <span>
            <Database /> Coverage store
          </span>
          <span>
            <Search /> Source search
          </span>
          <span>
            <Workflow /> OpenCode
          </span>
        </div>
      </Panel>
      <div className="split inspection">
        <Panel
          title="Event stream"
          action={
            <Button variant="link" onClick={consoleTab}>
              Full console
            </Button>
          }
        >
          {log}
        </Panel>
        <Panel title={selected.name} action={<Badge tone={selected.state}>{status(selected.state)}</Badge>}>
          <div className="stack pad">
            <p>{about()}</p>
            {selected.agent ? (
              <Composition usage={used[selected.agent]} />
            ) : (
              <small>Runs on this PC and uses no model tokens</small>
            )}
          </div>
          <div className="pad">
            {index === 3 ? (
              <Button variant="link" onClick={openSummary}>
                Open summary →
              </Button>
            ) : (
              <Button variant="link" onClick={() => go(index === 2 ? 'review' : 'coverage', r.inputs.core)}>
                {index === 2 ? 'Open gap review' : 'View coverage'} →
              </Button>
            )}
          </div>
        </Panel>
      </div>
    </div>
  )
}
