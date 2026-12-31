import { useState } from 'react'
import { Button, Empty, Heading, Metric, Notice, Panel, SortTable, Tabs } from '../../components/ui'
import { api, type Job, type Project, type CoverageSummary, type TestProposal } from '../../lib/api'
import { useRead, useAction } from '../../lib/async'
import { share } from '../../lib/run'
import { readViewFilter, type Navigate } from '../../app/navigation'
import { CategoryBar, CategoryLegend, Swatch } from './Categories'
import { Explorer, Queue } from './Explorer'
import { TriageJob } from './TriageJob'
import { TriageScope } from './TriageScope'
import { noun } from '../runs/metrics'
import { LoopDialog, type LoopTarget } from '../tests/LoopDialog'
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
  const [wanted, scopeTo] = useState<number>()
  const [loop, start] = useState<LoopTarget>()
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
  const recorded = s?.runs.filter((r) => r.run_id) ?? []
  // A run of another view, or one that is gone, does not limit this one.
  const run = recorded.some((r) => r.run_id === wanted) ? wanted : undefined
  const proposals = useRead<TestProposal[]>('projects/' + p.id + '/tests', version)
  const tests = {
    proposals: proposals.data?.filter((t) => t.view === view) ?? [],
    open: (id: number) => go('tests', String(id)),
    propose: async (gap: string) => {
      await api('POST', 'projects/' + p.id + '/tests', { view, gap })
      go('tests')
    },
    loop: start,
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
          </>
        }
      >
        {review ? 'Gap review' : 'Coverage'}
      </Heading>
      <div className="stack">
        <Notice>{error || problem}</Notice>
        {loop && (
          <LoopDialog
            project={p}
            gap={{ ...loop, view }}
            close={() => start(undefined)}
            started={() => go('tests')}
          />
        )}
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
            </div>
          </div>
        )}
        {s && (
          <TriageScope
            key={base}
            base={base}
            run={run}
            limit={p.settings.triage.limit}
            busy={busy}
            version={version}
          >
            <div className="row">
              {' '}
              <select
                className="compact"
                aria-label="Triage scope"
                value={run ?? ''}
                onChange={(e) => scopeTo(Number(e.target.value) || undefined)}
              >
                <option value="">All {noun(s.runs.length, 'recording')} combined</option>
                {recorded.map((r) => (
                  <option key={r.id} value={r.run_id!}>
                    Run #{r.run_id} · {r.name}
                  </option>
                ))}
              </select>
            </div>
          </TriageScope>
        )}
        {job && <TriageJob key={job.id} job={job} />}
        {!data && !error && <Empty>Loading coverage…</Empty>}
        {data && !s && (
          <Empty>
            {available.length
              ? 'No recordings in this view. Record or import a test run.'
              : 'Add project cores and AXF files first.'}
            {available.length ? (
              <Button onClick={() => go('history')}>Test runs</Button>
            ) : (
              <Button onClick={() => go('setup', '1')}>Project setup</Button>
            )}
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
              <Queue {...scope} key={base + run} run={run} target={target} summary={s} />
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
                                  if (
                                    confirm(
                                      'Remove this recording and recompute coverage? An imported test run is deleted.',
                                    )
                                  )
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
    </>
  )
}
