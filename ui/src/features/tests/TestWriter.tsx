import { useState } from 'react'
import { Badge, Button, Empty, Heading, Metric, Notice, Panel, Tabs } from '../../components/ui'
import { type Project, type TestJob, type TestProposal } from '../../lib/api'
import { useRead } from '../../lib/async'
import { CAUSES } from '../../lib/causes'
import type { Navigate } from '../../app/navigation'
import { Swatch } from '../coverage/Categories'
import { Existing } from './Existing'
import { Proposal } from './Proposal'
import { Progress } from './Progress'
import { status } from './proposals'
import { MacroNeeded, Targets } from './Targets'

const tabs = ['Next targets', 'Proposals', 'Existing tests'] as const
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
  const [tab, change] = useState<(typeof tabs)[number]>(initial ? 'Proposals' : 'Next targets')
  const [picked, pick] = useState(Number(initial) || 0)
  const path = 'projects/' + project.id + '/tests'
  const { data, error } = useRead<TestProposal[]>(path, version)
  return (
    <>
      <Heading actions={<Button onClick={() => go('review')}>Gap review</Button>}>Test writer</Heading>
      <div className="stack">
        <Notice>{error || problem}</Notice>
        {job && (
          <Progress
            job={job}
            proposals={data ?? []}
            path={path}
            go={go}
            open={(id) => {
              pick(id)
              change('Proposals')
            }}
          />
        )}
        <Tabs label="Test writer" items={tabs} value={tab} onChange={change} />
        {tab === 'Next targets' ? (
          <Targets project={project} path={path} version={version} busy={job?.state === 'running'} go={go} />
        ) : tab === 'Existing tests' ? (
          <Existing project={project} path={path} go={go} />
        ) : data ? (
          <Proposals project={project} rows={data} path={path} go={go} id={picked} pick={pick} />
        ) : (
          !error && <Empty>Loading proposals…</Empty>
        )}
      </div>
    </>
  )
}

function Proposals({
  project,
  rows,
  path,
  go,
  id,
  pick,
}: Pick<Props, 'project' | 'go'> & {
  rows: TestProposal[]
  path: string
  id: number
  pick: (id: number) => void
}) {
  const [shown, filter] = useState<Shown>('all')
  if (!rows.length)
    return project.settings.tests.macro ? (
      <Empty>No proposals yet. Choose Propose a test at one of the next targets.</Empty>
    ) : (
      <MacroNeeded go={go} />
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
