import { useState } from 'react'
import { Badge, Button, Empty, Heading, Metric, Notice, Panel, Tabs } from '../../components/ui'
import { api, type Project, type TestJob, type TestProposal } from '../../lib/api'
import { useAction, useRead } from '../../lib/async'
import { CAUSES } from '../../lib/causes'
import type { Navigate } from '../../app/navigation'
import { Swatch } from '../coverage/Categories'
import { tokens } from '../runs/metrics'
import { Existing } from './Existing'
import { Proposal } from './Proposal'
import { status } from './proposals'

const tabs = ['Proposals', 'Existing tests'] as const
const SHOWN = {
  all: { title: 'All proposals', has: () => true },
  review: { title: 'To review', has: (p: TestProposal) => p.kind === 'command' && p.state === 'proposed' },
  record: {
    title: 'To record',
    has: (p: TestProposal) =>
      p.state === 'approved' && ['', 'simulated', 'failed', 'unproven', 'reached'].includes(p.result),
  },
  reached: {
    title: 'Reached',
    has: (p: TestProposal) => p.result === 'reached' || p.result === 'confirmed',
  },
  missing: {
    title: 'Not possible today',
    has: (p: TestProposal) => p.kind !== 'command' && p.state !== 'rejected',
  },
}
type Shown = keyof typeof SHOWN
const keys = Object.keys(SHOWN) as Shown[]

type Props = {
  project: Project
  job: TestJob | null
  problem: string
  version: number
  go: Navigate
  initial?: string
}

export function TestWriter({ project, job, problem, version, go, initial }: Props) {
  const [tab, change] = useState<(typeof tabs)[number]>('Proposals')
  const path = 'projects/' + project.id + '/tests'
  const { data, error } = useRead<TestProposal[]>(path, version)
  return (
    <>
      <Heading actions={<Button onClick={() => go('review')}>Gap review</Button>}>Test writer</Heading>
      <div className="stack">
        <Notice>{error || problem}</Notice>
        {job && <Progress job={job} path={path} />}
        <Tabs label="Test writer" items={tabs} value={tab} onChange={change} />
        {tab === 'Existing tests' ? (
          <Existing project={project} path={path} go={go} />
        ) : data ? (
          <Proposals project={project} rows={data} path={path} go={go} initial={initial} />
        ) : (
          !error && <Empty>Loading proposals…</Empty>
        )}
      </div>
    </>
  )
}

function Progress({ job, path }: { job: TestJob; path: string }) {
  const { pending, error, execute } = useAction()
  const running = job.state === 'running'
  return (
    <Panel
      title="Test writer agent"
      action={
        running ? (
          <Button
            variant="danger"
            disabled={pending}
            onClick={() => execute(() => api('POST', path + '/stop'))}
          >
            Stop
          </Button>
        ) : (
          <Badge tone={job.state === 'failed' ? 'bad' : ''}>{job.state}</Badge>
        )
      }
    >
      <div className="pad stack">
        <p role="status">
          {running ? job.doing || 'Starting the agent…' : job.message}
          {job.usage.reported > 0 && <small> · {tokens(job.usage)} tokens</small>}
        </p>
        <Notice>{error}</Notice>
      </div>
    </Panel>
  )
}

function Proposals({
  project,
  rows,
  path,
  go,
  initial,
}: Pick<Props, 'project' | 'go' | 'initial'> & { rows: TestProposal[]; path: string }) {
  const [shown, filter] = useState<Shown>('all')
  const [id, pick] = useState(Number(initial) || 0)
  if (!rows.length)
    return project.settings.tests.macro ? (
      <Empty>
        No proposals yet. Accept the reason of a gap, then choose Propose a test there.
        <Button onClick={() => go('review')}>Gap review</Button>
      </Empty>
    ) : (
      <Empty>
        The agent has to know how the tester registers its tests. Enter the macro in the project setup.
        <Button onClick={() => go('setup', '4')}>Project setup</Button>
      </Empty>
    )
  const count = (key: Shown) => rows.filter(SHOWN[key].has).length
  const list = rows.filter(SHOWN[shown].has)
  const selected = list.find((p) => p.id === id) ?? list[0]
  return (
    <div className="stack">
      <div className="metrics">
        <Metric label="To review" value={count('review')} detail="Commands that wait for a decision" />
        <Metric label="To record" value={count('record')} detail="Approved, or reached only once" />
        <Metric
          label="Gaps reached"
          value={count('reached')}
          detail={rows.filter((p) => p.result === 'confirmed').length + ' confirmed by a second recording'}
        />
        <Metric label="Not possible today" value={count('missing')} detail="Need a new test or feature" />
      </div>
      <div className="row">
        <select
          className="compact"
          aria-label="Show proposals"
          value={shown}
          onChange={(e) => filter(keys.find((k) => k === e.target.value) ?? 'all')}
        >
          {keys.map((key) => (
            <option key={key} value={key}>
              {SHOWN[key].title} · {count(key)}
            </option>
          ))}
        </select>
      </div>
      {selected ? (
        <div className="split queue">
          <Panel title="Proposals">
            {list.map((p) => (
              <button key={p.id} className="gap" aria-pressed={p === selected} onClick={() => pick(p.id)}>
                <span className="between">
                  <code>{p.target.function || p.target.module}</code>
                  <small>#{p.id}</small>
                </span>
                <span className="ellipsis">{p.command || p.detail.needs}</span>
                <span className="between">
                  <span className="key">
                    <Swatch mark={p.detail.reason.category} />
                    {CAUSES[p.detail.reason.category].title}
                  </span>
                  <Badge tone={status(p).tone}>{status(p).text}</Badge>
                </span>
              </button>
            ))}
          </Panel>
          <Proposal key={selected.id + selected.state} proposal={selected} path={path} go={go} />
        </div>
      ) : (
        <Empty>No proposals in this selection.</Empty>
      )}
    </div>
  )
}
