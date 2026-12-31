import { useState } from 'react'
import { Button, Empty, Notice, Panel, SortTable } from '../../components/ui'
import { api, type Project, type Targets as Found } from '../../lib/api'
import { useAction, useRead } from '../../lib/async'
import { CAUSES } from '../../lib/causes'
import { viewFilter, type Navigate } from '../../app/navigation'
import { Swatch } from '../coverage/Categories'
import { count, noun } from '../runs/metrics'
import { LoopDialog } from './LoopDialog'
import { lines } from './proposals'

const AREAS = { high: 'Important', '': 'Normal', low: 'Minor' }

/** The agent has to know the tests that exist before it can propose one. */
export const MacroNeeded = ({ go }: { go: Navigate }) => (
  <Empty>
    The agent has to know how the tester registers its tests. Enter the macro in the project setup.
    <Button onClick={() => go('setup', '4')}>Project setup</Button>
  </Empty>
)

/** Which gaps to reach first: accepted ones that a test can help with, by importance. */
export function Targets({
  project,
  path,
  version,
  busy,
  go,
}: {
  project: Project
  path: string
  version: number
  busy: boolean
  go: Navigate
}) {
  const { data, error } = useRead<Found>(path + '/targets', version)
  const { pending, error: problem, execute } = useAction()
  const [loop, start] = useState<Found['rows'][number]>()
  if (!project.settings.tests.macro) return <MacroNeeded go={go} />
  const waiting = data?.to_review
    ? noun(data.to_review, 'more gap') + ' could get a test. Accept or reject the reason first.'
    : ''
  return (
    <div className="stack">
      <Notice>{error || problem}</Notice>
      {loop && <LoopDialog project={project} gap={loop} close={() => start(undefined)} started={() => {}} />}
      {!data && !error && <Empty>Loading targets…</Empty>}
      {data && !data.total && (
        <Empty>
          {waiting ||
            'No targets yet. Run triage, then accept the reason of a gap that a test can help with.'}
          <Button onClick={() => go('review')}>Gap review</Button>
        </Empty>
      )}
      {data && data.total > 0 && (
        <Panel
          title="Next targets"
          action={
            <small>
              {data.total > data.rows.length
                ? 'The first ' + data.rows.length + ' of ' + count(data.total) + ' gaps'
                : noun(data.total, 'gap')}
            </small>
          }
        >
          <SortTable
            columns={[
              { title: 'Function', by: (r) => r.function || r.module },
              { title: 'Reason', by: (r) => CAUSES[r.category].title },
              { title: 'Importance', by: (r) => r.importance },
              { title: 'Area', by: (r) => AREAS[r.area] },
              { title: 'Lines', by: (r) => r.lines.length },
              { title: 'View', by: (r) => r.view },
              { title: 'Action' },
            ]}
            rows={data.rows}
          >
            {(r) => (
              <tr key={r.view + r.gap}>
                <td className="about">
                  <button className="link mono" onClick={() => go('review', viewFilter(r.view, r))}>
                    {r.function || r.module}
                  </button>
                  <small>
                    {lines(r.lines)} of {r.file.split(/[\\/]/).at(-1)}
                  </small>
                </td>
                <td className="about">
                  <span className="key">
                    <Swatch mark={r.category} />
                    {CAUSES[r.category].title}
                  </span>
                  <small>{r.summary}</small>
                </td>
                <td>
                  <strong>{r.importance}</strong> / 100
                </td>
                <td>{AREAS[r.area]}</td>
                <td>{r.lines.length}</td>
                <td>{r.view}</td>
                <td>
                  <div className="row">
                    <Button
                      disabled={pending || busy}
                      onClick={() => execute(() => api('POST', path, { view: r.view, gap: r.gap }))}
                    >
                      Propose a test
                    </Button>
                    <Button disabled={pending || busy} onClick={() => start(r)}>
                      Start loop
                    </Button>
                  </div>
                </td>
              </tr>
            )}
          </SortTable>
        </Panel>
      )}
      {data && data.total > 0 && waiting && (
        <p className="sub">
          {waiting}{' '}
          <Button variant="link" onClick={() => go('review')}>
            Gap review
          </Button>
        </p>
      )}
    </div>
  )
}
