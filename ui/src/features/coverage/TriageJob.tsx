import { useEffect, useRef, useState } from 'react'
import { Badge, Button, Empty, Notice, Panel } from '../../components/ui'
import { api, type AgentStep, type Job } from '../../lib/api'
import { useAction, useRead } from '../../lib/async'
import { doingNow } from '../../lib/run'
import { tokens } from '../runs/metrics'

type Gap = Job['gaps'][number]

const STATES: Record<Gap['state'], string> = {
  waiting: 'Waiting',
  running: 'Starting',
  done: 'Explained',
  skipped: 'Skipped',
  failed: 'No answer',
}
const KINDS: Record<AgentStep['kind'], string> = {
  thought: 'Reasoning',
  text: 'Message',
  tool: 'Tool call',
  problem: 'Problem',
}

/** The triage at work, or the last one, with what the agent thinks about each gap. Its key is the ID of the job. */
export function TriageJob({ job }: { job: Job }) {
  const { pending, error, execute } = useAction()
  const [picked, pick] = useState('')
  const [live] = useState(job.state === 'running') // Stays open for reading when the work ends.
  // Without a choice it follows the work.
  const shown =
    job.gaps.find((g) => g.id === picked) ??
    job.gaps.find((g) => g.state === 'running') ??
    job.gaps.findLast((g) => g.steps) ??
    job.gaps[0]
  const running = job.state === 'running'
  return (
    <Panel
      title={'Triage · ' + job.view + (job.run_id ? ' · run #' + job.run_id : '')}
      action={
        running ? (
          <Button
            disabled={pending}
            variant="danger"
            onClick={() => execute(() => api('POST', 'explain/stop'))}
          >
            Stop triage
          </Button>
        ) : (
          <Badge>{job.state}</Badge>
        )
      }
    >
      <div className="pad stack">
        <Notice>{error}</Notice>
        <p>
          {job.gaps.filter((g) => g.state === 'done').length} / {job.gaps.length} explained ·{' '}
          {tokens(job.usage)} tokens　{running ? doingNow(job) : job.message}
        </p>
        <details open={live}>
          <summary>Reasoning, messages and tool calls</summary>
          <div className="thinking">
            <div>
              {job.gaps.map((g) => (
                <button key={g.id} className="gap" aria-pressed={shown === g} onClick={() => pick(g.id)}>
                  <code>{g.function || g.module}</code>
                  <small>{g.doing || g.text || STATES[g.state]}</small>
                </button>
              ))}
            </div>
            {shown && <Steps key={shown.id} gap={shown} job={job.id} />}
          </div>
        </details>
      </div>
    </Panel>
  )
}

function Steps({ gap, job }: { gap: Gap; job: number }) {
  const { data, error } = useRead<AgentStep[]>('explain/gaps/' + gap.id, job + '.' + gap.steps)
  const list = useRef<HTMLDivElement>(null)
  const follow = useRef(true) // Until the user scrolls up to read.
  useEffect(() => {
    if (follow.current && list.current) list.current.scrollTop = list.current.scrollHeight
  }, [data])
  const silent = gap.steps > 0 && gap.state !== 'running' && data?.every((s) => s.kind !== 'thought')
  return (
    <div
      ref={list}
      className="steps"
      role="log"
      aria-label={'Reasoning about ' + (gap.function || gap.module)}
      onScroll={({ currentTarget: at }) => {
        follow.current = at.scrollHeight - at.scrollTop - at.clientHeight < 40
      }}
    >
      <Notice>{error}</Notice>
      {!gap.steps && (
        <Empty>
          {gap.state === 'running'
            ? 'The agent is starting…'
            : gap.state === 'waiting'
              ? 'The agent has not started on this gap'
              : 'The agent did not work on this gap'}
        </Empty>
      )}
      {silent && <p>The model sent no reasoning for this gap, only its messages and tool calls.</p>}
      {data?.map((s, i) => (
        <div key={i} data-kind={s.kind}>
          <small>
            {KINDS[s.kind]} · {new Date(s.at * 1000).toLocaleTimeString([], { hour12: false })}
          </small>
          {s.kind === 'tool' ? (
            <details>
              <summary>
                <code>{s.text}</code> {s.refused ? '· refused' : ''}
                {s.arguments && <code className="given">{s.arguments.replace(/\s+/g, ' ')}</code>}
              </summary>
              {s.arguments && <pre aria-label="Arguments">{s.arguments}</pre>}
              <pre aria-label="Answer">{s.answer}</pre>
            </details>
          ) : (
            <p>{s.text}</p>
          )}
        </div>
      ))}
    </div>
  )
}
