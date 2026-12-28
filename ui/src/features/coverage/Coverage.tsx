import { useState } from 'react'
import { Upload } from 'lucide-react'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  Heading,
  Input,
  Metric,
  Notice,
  Panel,
  Select,
  SortTable,
  Tabs,
  Toggle,
} from '../../components/ui'
import {
  api,
  importCoverage,
  type Job,
  type Project,
  type CoverageSummary,
  type TestProposal,
} from '../../lib/api'
import { useRead, useAction } from '../../lib/async'
import { share } from '../../lib/run'
import { readViewFilter, type Navigate } from '../../app/navigation'
import { CategoryBar, CategoryLegend, Swatch } from './Categories'
import { Explorer, Queue } from './Explorer'
import { tokens, noun } from '../runs/metrics'
import { CAUSES, ALL } from '../../lib/causes'

type Props = {
  project: Project
  review: boolean
  job: Job | null
  version: number
  go: Navigate
  initial?: string
}
const integrity = (r: CoverageSummary['runs'][number]) => (r.complete ? 'Complete' : 'Hits only')
const tabs = ['Source', 'Categories', 'Recordings'] as const

export function Coverage({ project: p, review, job, version, go, initial }: Props) {
  const path = 'projects/' + p.id + '/coverage'
  const { data, error } = useRead<Record<string, CoverageSummary | null>>(path, version)
  const link = readViewFilter(initial)
  const [pick, select] = useState(link.view)
  const [tab, change] = useState<(typeof tabs)[number]>('Source')
  const [cause, filter] = useState('')
  const [adding, add] = useState(false)
  const { pending, error: problem, execute } = useAction()
  const available = Object.keys(p.settings.cores).filter((c) => p.axfs[p.settings.images[c]])
  const views = Object.keys(data ?? {})
  const view =
    pick && views.includes(pick)
      ? pick
      : (views.find((v) => review && data?.[v]?.to_review) ?? views.find((v) => data?.[v]) ?? available[0])
  const s = data?.[view],
    base = path + '/' + view
  const busy = job?.state === 'running'
  const proposals = useRead<TestProposal[]>('projects/' + p.id + '/tests', version)
  const tests = {
    proposals: proposals.data?.filter((t) => t.view === view) ?? [],
    open: (id: number) => go('tests', String(id)),
    propose: async (gap: string) => {
      await api('POST', 'projects/' + p.id + '/tests', { view, gap })
      go('tests')
    },
  }
  const scope = { base, version, busy, tests }
  // What a link points to belongs to the view of the link.
  const target = view === link.view ? link.target : undefined
  return (
    <>
      <Heading
        actions={
          <>
            {s && (
              <>
                <a className="btn plain" href={'/api/' + base + '/report?format=html'} download>
                  Export HTML
                </a>
                <a className="btn plain" href={'/api/' + base + '/report?format=xlsx'} download>
                  Export XLSX
                </a>
              </>
            )}
            {!!available.length && (
              <Button onClick={() => add(true)}>
                <Upload />
                Import XML
              </Button>
            )}
          </>
        }
      >
        {review ? 'Gap review' : 'Coverage'}
      </Heading>
      <div className="stack">
        <Notice>{error || problem}</Notice>
        {data && !!available.length && (
          <div className="between">
            <select
              className="compact"
              aria-label="Coverage view"
              value={view}
              onChange={(e) => select(e.target.value)}
            >
              {views.map((v) => (
                <option key={v} value={v}>
                  {v}
                  {Object.hasOwn(p.settings.cores, v) ? '' : ' · shared image'}
                  {data[v] ? ' · ' + noun(data[v].gaps, 'gap') : ''}
                </option>
              ))}
            </select>
            <div className="row">
              <Button onClick={() => go(review ? 'coverage' : 'review', view)}>
                {review ? 'View coverage' : 'Gap review'}
              </Button>
              <Button
                variant="primary"
                disabled={pending || busy || !s?.open_gaps}
                onClick={() =>
                  execute(() => api('POST', base + '/explain', { limit: p.settings.triage.limit }))
                }
              >
                Explain gaps
              </Button>
            </div>
          </div>
        )}
        {job && (
          <Panel
            title={'Triage · ' + job.view}
            action={
              busy ? (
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
              <p>
                {job.gaps.filter((g) => g.state === 'done').length} / {job.gaps.length} explained ·{' '}
                {tokens(job.usage)} tokens　{job.doing || job.message}
              </p>
              <details>
                <summary>Session details</summary>
                {job.gaps.map((g) => (
                  <p key={g.id}>
                    {g.function} · {g.state}　{g.text}
                  </p>
                ))}
              </details>
            </div>
          </Panel>
        )}
        {!data && !error && <Empty>Loading coverage…</Empty>}
        {data && !s && (
          <Empty>
            {available.length ? 'No recordings in this view.' : 'Add project cores and AXF files first.'}
            <Button onClick={() => go('setup', available.length ? undefined : '1')}>Project setup</Button>
          </Empty>
        )}
        {s && (
          <>
            <div className="metrics">
              <Metric
                label="Lines reached"
                value={share(s.hit + s.partial, s.hit + s.partial + s.missed + s.unknown)}
                detail={s.hit + ' full · ' + s.partial + ' partial'}
              />
              <Metric
                label="Branch directions"
                value={share(s.ways_seen, s.ways)}
                detail={s.ways_seen + ' of ' + s.ways}
              />
              <Metric
                label="Unexplained"
                value={s.open_gaps}
                detail={noun(s.gaps, 'gap') + ' · ' + s.to_review + ' to review'}
              />
              <Metric
                label="Unknown lines"
                value={s.unknown}
                detail={
                  s.why.overlay +
                  ' overlay · ' +
                  s.why.recording +
                  ' recording' +
                  (s.why.no_state ? ' · ' + s.why.no_state + ' without a state' : '')
                }
              />
            </div>
            {review ? (
              <Queue {...scope} key={base} target={target} summary={s} />
            ) : (
              <>
                <Panel
                  title="Lines by category"
                  action={
                    cause && (
                      <Button variant="link" onClick={() => filter('')}>
                        Clear filter
                      </Button>
                    )
                  }
                >
                  <div className="pad stack">
                    <CategoryBar row={s} label={'All lines of ' + view} />
                    <CategoryLegend
                      row={s}
                      always={p.settings.triage.allowed}
                      picked={cause}
                      pick={(c) => {
                        filter(c)
                        change('Source')
                      }}
                    />
                  </div>
                </Panel>
                <div>
                  <Tabs label="Coverage details" items={tabs} value={tab} onChange={change} />
                  {tab === 'Source' && (
                    <Explorer key={base} {...scope} target={target} cause={cause} select={filter} />
                  )}
                  {tab === 'Categories' && (
                    <Panel>
                      <SortTable
                        columns={[
                          { title: 'Category', by: (c) => CAUSES[c].title },
                          { title: 'Lines', by: (c) => s.causes[c] },
                          { title: 'Share of all lines', by: (c) => s.causes[c] },
                          { title: 'Next step' },
                        ]}
                        rows={ALL.filter((c) => s.causes[c])}
                      >
                        {(c) => (
                          <tr key={c}>
                            <td>
                              <span className="key">
                                <Swatch mark={c} />
                                {CAUSES[c].title}
                              </span>
                            </td>
                            <td>{s.causes[c]}</td>
                            <td>{share(s.causes[c] ?? 0, s.hit + s.partial + s.missed + s.unknown)}</td>
                            <td>{CAUSES[c].next}</td>
                          </tr>
                        )}
                      </SortTable>
                    </Panel>
                  )}
                  {tab === 'Recordings' && (
                    <Panel>
                      <SortTable
                        columns={[
                          { title: 'Recording', by: (r) => (r.run_id ? '#' + r.run_id + ' ' : '') + r.name },
                          { title: 'Core', by: (r) => r.core },
                          { title: 'Integrity', by: integrity },
                          { title: 'Reached', by: (r) => r.hits },
                          { title: 'New lines', by: (r) => r.new },
                          { title: 'New directions', by: (r) => r.new_ways },
                          { title: 'Unique', by: (r) => r.only },
                          { title: 'Action' },
                        ]}
                        rows={s.runs}
                      >
                        {(r) => (
                          <tr key={r.id}>
                            <td>
                              {r.run_id ? (
                                <button className="link" onClick={() => go(r.run_id!)}>
                                  #{r.run_id} · {r.name}
                                </button>
                              ) : (
                                r.name
                              )}
                            </td>
                            <td>{r.core}</td>
                            <td>{integrity(r)}</td>
                            <td>{r.hits}</td>
                            <td>{r.new}</td>
                            <td>{r.new_ways}</td>
                            <td>{r.only}</td>
                            <td>
                              <Button
                                disabled={pending}
                                variant="danger"
                                onClick={() => {
                                  if (confirm('Remove this recording and recompute coverage?'))
                                    execute(() => api('DELETE', 'coverage/' + r.id))
                                }}
                              >
                                Remove
                              </Button>
                            </td>
                          </tr>
                        )}
                      </SortTable>
                    </Panel>
                  )}
                </div>
              </>
            )}
          </>
        )}
      </div>
      {adding && (
        <Import
          project={p}
          cores={available}
          initial={view}
          close={() => add(false)}
          done={(core) => {
            select(core)
            add(false)
          }}
        />
      )}
    </>
  )
}

function Import({
  project,
  cores,
  initial,
  close,
  done,
}: {
  project: Project
  cores: string[]
  initial: string
  close: () => void
  done: (core: string) => void
}) {
  const [name, set] = useState('')
  const [core, pick] = useState(cores.includes(initial) ? initial : cores[0])
  const [file, choose] = useState<File>()
  const [complete, check] = useState(false)
  const { execute, pending, error } = useAction()
  return (
    <Dialog title="Import coverage" close={close}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault()
          if (file)
            execute(async () => {
              await importCoverage(project.id, { core, name: name || file.name, complete }, file)
              done(core)
            })
        }}
      >
        <Select label="Core" value={core} onChange={(e) => pick(e.target.value)}>
          {cores.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </Select>
        <Input
          label="ListLine XML"
          type="file"
          accept=".xml"
          required
          onChange={(e) => choose(e.target.files?.[0])}
        />
        <Input label="Recording name" value={name} onChange={(e) => set(e.target.value)} />
        <Toggle checked={complete} onChange={check}>
          Full capture with no trace errors or overflow
        </Toggle>
        <Notice>{error}</Notice>
        <Button type="submit" disabled={pending || !file} variant="primary">
          Import
        </Button>
      </form>
    </Dialog>
  )
}
