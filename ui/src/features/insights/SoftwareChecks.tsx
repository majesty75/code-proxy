import { useState } from 'react'
import { Badge, Empty, Metric, Notice, Panel, Table } from '../../components/ui'
import type { Checks, Project, Suite } from '../../lib/api'
import { useRead } from '../../lib/async'
import { started } from '../../lib/run'
import { noun } from '../runs/metrics'

const amount = (suites: Suite[], state: Suite['tests'][number]['state']) =>
  suites.reduce((sum, s) => sum + s.tests.filter((t) => t.state === state).length, 0)
/** test_a_run_stops becomes “a run stops”, as does the path of a UI test. */
export const readable = (name: string) =>
  (name.split('/').at(-1) ?? name)
    .replace(/\.test\.tsx?$/, '')
    .replace(/^test_/, '')
    .replaceAll('_', ' ')
const STATE = { passed: 'Passed', failed: 'Failed', skipped: 'Skipped' }
const TONE = { passed: 'ok', failed: 'bad', skipped: 'warn' }

export function SoftwareChecks({ project, agentProblem }: { project: Project; agentProblem: string }) {
  const { data, error } = useRead<Checks | null>('checks')
  return (
    <div className="stack">
      <Notice>{error}</Notice>
      {data ? (
        <Results checks={data} />
      ) : (
        <Panel title="Test results">
          <Empty>
            {data === undefined && !error
              ? 'Loading results…'
              : 'No test results are recorded. Run tools/record_checks.py before building the package.'}
          </Empty>
        </Panel>
      )}
      <Readiness project={project} agentProblem={agentProblem} />
    </div>
  )
}

function Results({ checks: c }: { checks: Checks }) {
  const [filter, search] = useState('')
  const failed = amount(c.suites, 'failed')
  const query = filter.toLowerCase()
  const areas = [
    { key: 'backend', title: 'Recording, coverage and server' },
    { key: 'frontend', title: 'Interface' },
  ] as const
  return (
    <>
      <div className="metrics">
        <Metric
          label="Software checks"
          value={failed ? noun(failed, 'failure') : 'All passed'}
          detail={
            noun(amount(c.suites, 'passed'), 'passed check') +
            ' · ' +
            amount(c.suites, 'skipped') +
            ' skipped'
          }
        />
        <Metric label="Suites" value={c.suites.length} detail="Backend and interface" />
        <Metric
          label="Recorded"
          value={started(c.recorded)}
          detail={'Python ' + c.python + ' · ' + c.system}
        />
        <Metric
          label="Build"
          value={c.commit || '—'}
          detail={c.modified ? 'With changes that are not committed' : 'As committed'}
        />
      </div>
      <p>
        These tests use stand-ins for the board, TRACE32 and OpenCode. They say nothing about the hardware on
        this bench.
      </p>
      <input
        aria-label="Search checks"
        placeholder="Enter test name"
        value={filter}
        onChange={(e) => search(e.target.value)}
      />
      {areas.map(({ key, title }) => {
        const suites = c.suites
          .filter((s) => s.area === key)
          .map((s) => ({
            ...s,
            tests: s.tests.filter((t) => (s.name + ' ' + readable(t.name)).toLowerCase().includes(query)),
          }))
          .filter((s) => s.tests.length)
        return (
          <Panel key={key} title={title} action={<small>{noun(suites.length, 'suite')}</small>}>
            {!suites.length && <Empty>No matching checks</Empty>}
            {suites.map((s) => {
              const bad = amount([s], 'failed')
              return (
                <details className="suite" key={s.name} open={bad > 0 || !!query}>
                  <summary>
                    <span>{readable(s.name)}</span>
                    <small>
                      {noun(s.tests.length, 'check')} · {s.seconds.toFixed(1)} s
                    </small>
                    <Badge tone={bad ? 'bad' : 'ok'}>{bad ? bad + ' failed' : 'Passed'}</Badge>
                  </summary>
                  <ul>
                    {s.tests.map((t, i) => (
                      <li key={i}>
                        <Badge tone={TONE[t.state]}>{STATE[t.state]}</Badge>
                        {readable(t.name)}
                      </li>
                    ))}
                  </ul>
                </details>
              )
            })}
          </Panel>
        )
      })}
    </>
  )
}

/** What this project still needs on this PC. */
function Readiness({ project: p, agentProblem }: { project: Project; agentProblem: string }) {
  const { cores, images } = p.settings
  const rows: { name: string; good: boolean; text: string }[] = [
    {
      name: 'Firmware index',
      good: !!p.sources,
      text: p.sources ? noun(p.sources.functions, 'function') : p.problem || 'No index',
    },
    {
      name: 'Tester index',
      good: !!p.tester_sources || !p.tester_root,
      text: p.tester_sources ? noun(p.tester_sources.functions, 'function') : 'Optional, not set up',
    },
    {
      name: 'OpenCode',
      good: !agentProblem,
      text: agentProblem || 'Installed. The sign-in is only checked when an agent starts.',
    },
    ...Object.entries(cores).map(([id, core]) => {
      const problem =
        p.cmm_problems[id] ||
        (!core.launch && 'Missing launch command') ||
        (!p.axfs[images[id]]?.stats && 'Missing AXF index') ||
        ''
      return { name: 'Core ' + id, good: !problem, text: problem || 'Configured' }
    }),
  ]
  return (
    <Panel title="Readiness of this project">
      <Table columns={['Part', 'State', 'Observation']}>
        {rows.map((row) => (
          <tr key={row.name}>
            <td>{row.name}</td>
            <td>
              <Badge tone={row.good ? 'ok' : 'warn'}>{row.good ? 'Ready' : 'Check'}</Badge>
            </td>
            <td>{row.text}</td>
          </tr>
        ))}
      </Table>
    </Panel>
  )
}
