import { useEffect, useState } from 'react'
import { Button, Empty, Notice } from '../components/ui'
import { useRead } from '../lib/async'
import type { Insights } from '../lib/api'
import { ProjectList } from '../features/projects/ProjectList'
import { Setup } from '../features/projects/Setup'
import { NewRun } from '../features/runs/NewRun'
import { History } from '../features/runs/History'
import { RunView } from '../features/runs/RunView'
import { Coverage } from '../features/coverage/Coverage'
import { Overview } from '../features/insights/Overview'
import { Impact } from '../features/insights/Impact'
import { ProposedRun } from '../features/tests/ProposedRun'
import { TestWriter } from '../features/tests/TestWriter'
import { Shell } from './Shell'
import { navigate, readPlace, type Navigate } from './navigation'
import { useHarness } from './useHarness'

export function App() {
  const [place, setPlace] = useState(readPlace)
  const page = place?.page
  const { state, online, error, refresh, version, events, samples } = useHarness(
    typeof page === 'number' ? page : undefined,
  )
  const project = state?.projects.find((p) => p.id === place?.project)
  const insights = useRead<Insights>(project ? 'projects/' + project.id + '/insights' : null, version)
  useEffect(() => {
    const update = () => setPlace(readPlace())
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  if (!state)
    return (
      <Empty>
        {error || (online ? 'Loading projects…' : 'Connecting to the harness…')}
        <Button onClick={() => location.reload()}>Retry</Button>
      </Empty>
    )
  const runs = state.runs.filter((r) => r.project_id === project?.id)
  const run = runs.find((r) => r.id === page)
  const go: Navigate = (next, filter) => {
    if (project) navigate({ project: project.id, page: next, filter })
  }
  const job = state.explain?.project_id === project?.id ? state.explain : null
  const active = state.runs.find((r) => r.id === state.active)
  const filter = place?.filter
  function screen() {
    if (!project || !state) return <ProjectList state={state!} refresh={refresh} />
    switch (page) {
      case 'setup':
        return (
          <Setup
            project={project}
            runs={runs}
            refresh={refresh}
            canPick={state.can_pick}
            problem={state.agent_problem}
            links={state.links}
            initial={filter}
          />
        )
      case 'new': {
        const props = { project, active, refresh, demo: state.demo, go }
        const proposal = /^t(\d+)$/.exec(filter ?? '')
        return proposal ? (
          <ProposedRun {...props} id={Number(proposal[1])} />
        ) : (
          <NewRun {...props} previous={runs.find((r) => String(r.id) === filter && !r.inputs.imported)} />
        )
      }
      case 'tests':
        return (
          <TestWriter
            project={project}
            job={state.tests?.project_id === project.id ? state.tests : null}
            problem={state.agent_problem}
            version={version}
            go={go}
            initial={filter}
          />
        )
      case 'history':
        return <History project={project} runs={runs} go={go} filter={filter} />
      case 'review':
      case 'coverage':
        return (
          <Coverage
            project={project}
            version={version}
            job={job}
            go={go}
            review={page === 'review'}
            initial={filter}
          />
        )
      case 'impact':
      case 'summary':
        return insights.data ? (
          page === 'summary' ? (
            <Overview project={project} runs={runs} data={insights.data} go={go} />
          ) : (
            <Impact
              project={project}
              data={insights.data}
              refresh={refresh}
              agentProblem={state.agent_problem}
            />
          )
        ) : (
          <Empty>{insights.error || 'Reading project evidence…'}</Empty>
        )
      default:
        return run ? (
          <RunView
            run={run}
            reviewed={insights.data?.quality.by_run[run.id] ?? 0}
            baseline={project.settings.baseline}
            rates={project.settings.rates}
            samples={samples}
            steps={state.steps}
            events={events}
            go={go}
            coverage={'projects/' + project.id + '/coverage/' + run.inputs.core}
            limit={project.settings.triage.limit}
            version={version}
            busy={state.explain?.state === 'running'}
            job={job?.run_id === run.id ? job : null}
          />
        ) : (
          <Empty>
            Run unavailable<Button onClick={() => go('history')}>Test runs</Button>
          </Empty>
        )
    }
  }
  return (
    <Shell
      state={state}
      project={project}
      runs={runs}
      go={go}
      page={page}
      online={online}
      review={insights.data?.review ?? 0}
    >
      <main key={[project?.id, page, filter].join('/')}>
        {!online && <Notice>Connection lost. Reconnecting…</Notice>}
        <Notice>{error}</Notice>
        {screen()}
      </main>
    </Shell>
  )
}
