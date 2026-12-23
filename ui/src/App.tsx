import { useCallback, useEffect, useRef, useState } from 'react'
import { api, STATUS, type Devices, type Inputs, type Problem, type Project, type Run, type RunEvent, type Settings, type State } from './api'
import { Coverage } from './Coverage'
import { Home } from './Home'
import { Icon } from './Icon'
import { NewRun } from './NewRun'
import { setupLacks, type Section } from './project'
import { duration, merge, shortCommand, started } from './run'
import { RunView } from './RunView'
import { Setup } from './Setup'

type Page = 'new' | 'coverage' | 'setup' | number
/** Nothing open means the list of all projects. */
type Place = { project: number; page: Page; section?: Section } | null

/** The inputs and settings in this window are newer than what the server sends while the user types. */
const keepEdits = (old: Project[], next: Project[]) => next.map((p) => {
  const edited = old.find((o) => o.id === p.id)
  return edited ? { ...p, inputs: edited.inputs, settings: edited.settings } : p
})

export function App() {
  const [state, setState] = useState<State | null>(null)
  const [place, setPlace] = useState<Place>(null)
  const [problems, setProblems] = useState<Problem[]>([])
  const [events, setEvents] = useState<RunEvent[]>([])
  const [sidebar, setSidebar] = useState(true)
  const [error, setError] = useState('')
  const [online, setOnline] = useState(true)
  const [devices, setDevices] = useState<Devices | null>(null)
  const [imports, setImports] = useState(0)
  /** Run whose events are shown. */
  const shown = useRef<number | null>(null)

  const fail = useCallback((e: Error) => setError(e.message), [])

  const load = useCallback(async (id: number) => {
    const body = await api<{ run: Run; events: RunEvent[] }>('GET', `runs/${id}`)
    if (shown.current === id) setEvents((old) => merge(old, body.events))
  }, [])

  const go = useCallback((next: Place) => {
    shown.current = typeof next?.page === 'number' ? next.page : null
    setPlace(next)
    setEvents([])
    setError('')
    if (shown.current !== null) load(shown.current).catch(fail)
  }, [load, fail])

  const loadProjects = useCallback(async () => {
    const next = await api<Project[]>('GET', 'projects')
    setState((old) => old && { ...old, projects: keepEdits(old.projects, next) })
  }, [])

  useEffect(() => {
    let first = true
    const stream = new EventSource('/api/events')
    // Also runs after a reconnect, so nothing that happened in between is lost.
    stream.onopen = async () => {
      try {
        const next = await api<State>('GET', 'state')
        setOnline(true)
        setState((old) => (old ? { ...next, projects: keepEdits(old.projects, next.projects) } : next))
        if (first) {
          first = false
          const active = next.runs.find((r) => r.id === next.active)
          if (active?.project_id) go({ project: active.project_id, page: active.id })
        } else if (shown.current !== null) await load(shown.current)
      } catch (e) {
        fail(e as Error)
      }
    }
    stream.onerror = () => setOnline(false)
    stream.onmessage = ({ data }) => {
      const message: { type: 'event'; event: RunEvent } | { type: 'run'; run: Run } | { type: 'projects' } | { type: 'coverage' } = JSON.parse(data)
      if (message.type === 'event') {
        if (message.event.run_id === shown.current) setEvents((old) => merge(old, [message.event]))
      } else if (message.type === 'coverage') {
        setImports((n) => n + 1)
      } else if (message.type === 'projects') {
        loadProjects().catch(fail)
      } else {
        const { run } = message
        setState((old) => old && {
          ...old,
          runs: [run, ...old.runs.filter((r) => r.id !== run.id)].sort((a, b) => b.id - a.id),
          active: run.status === 'running' ? run.id : old.active === run.id ? null : old.active,
        })
      }
    }
    return () => stream.close()
  }, [go, load, loadProjects, fail])

  const saving = useRef<Record<string, number>>({})
  /** Shows a change at once and saves it when the user stops typing. */
  const edit = useCallback((id: number, change: { inputs: Inputs } | { settings: Settings }) => {
    setState((old) => old && { ...old, projects: old.projects.map((p) => (p.id === id ? { ...p, ...change } : p)) })
    const [[part, value]] = Object.entries(change)
    const path = `projects/${id}/${part}`
    clearTimeout(saving.current[path])
    saving.current[path] = window.setTimeout(() => api('PUT', path, value).catch(fail), 250)
  }, [fail])

  const project = state?.projects.find((p) => p.id === place?.project)
  const page = project && place?.page
  const picking = page === 'new'

  // Boards come and go, so the list stays fresh while the user picks one.
  useEffect(() => {
    if (!picking || !online) return
    let timer = 0
    let stale = false
    const look = async () => {
      if (!document.hidden) {
        const next = await api<Devices>('GET', 'devices').catch(() => null)
        if (stale) return
        if (next) setDevices((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next))
      }
      timer = window.setTimeout(look, 3000)
    }
    look()
    return () => { stale = true; clearTimeout(timer) }
  }, [picking, online])

  useEffect(() => {
    if (!picking || !project) return
    // With one choice there is nothing to choose. Something the user picked is never swapped for another one.
    const { inputs } = project
    const only = <T,>(list: T[] = []) => (list.length === 1 ? list[0] : null)
    const pick = (kind: 'driver' | 'tester') =>
      project.files.some((f) => f.id === inputs[kind]) ? inputs[kind] : only(project.files.filter((f) => f.kind === kind))?.id ?? inputs[kind]
    const filled = {
      ...inputs, driver: pick('driver'), tester: pick('tester'),
      device: inputs.device || (only(devices?.devices.filter((d) => !d.problem))?.serial ?? ''),
    }
    if (filled.driver !== inputs.driver || filled.tester !== inputs.tester || filled.device !== inputs.device) {
      edit(project.id, { inputs: filled })
      return
    }
    let stale = false
    api<Problem[]>('POST', `projects/${project.id}/check`, project.inputs).then((p) => !stale && setProblems(p), fail)
    return () => { stale = true }
  }, [picking, project, devices, edit, fail])

  if (!state) {
    return <p className="loading">{online ? 'Loading…' : 'The harness is not running. Start it again and this window reconnects.'}</p>
  }
  const runs = project ? state.runs.filter((r) => r.project_id === project.id) : []
  const run = runs.find((r) => r.id === page)
  const open = (next: Page, section?: Section) => project && go({ project: project.id, page: next, section })
  const active = state.runs.find((r) => r.id === state.active)
  const elsewhere = active?.project_id !== project?.id ? state.projects.find((p) => p.id === active?.project_id)?.name : undefined
  const openActive = () => active?.project_id && go({ project: active.project_id, page: active.id })

  return (
    <div className="app">
      <header className="titlebar">
        {project && <button className="icon" aria-label="Show or hide the run list" aria-pressed={sidebar} onClick={() => setSidebar(!sidebar)}><Icon name="sidebar" size={18} /></button>}
        <span className="brand">{project ? <><button onClick={() => go(null)}>Coverage harness</button> <i>/</i> {project.name}</> : 'Coverage harness'}</span>
        {state.demo && <span className="simulated">Simulated runs: no board, no TRACE32, invented values</span>}
        {active && active.id !== page && (
          <button className="link active-run" onClick={openActive}><i className="spinner" /> Run {active.id}{elsewhere && ` of ${elsewhere}`} is active</button>
        )}
      </header>

      <div className="body">
        {project && sidebar && (
          <nav className="sidebar" aria-label="Main">
            <button className="nav all" onClick={() => go(null)}><Icon name="back" size={18} /> All projects</button>
            <button className={`nav ${page === 'new' ? 'on' : ''}`} onClick={() => open('new')}><Icon name="plus" size={18} /> New test run</button>
            <button className={`nav ${page === 'coverage' ? 'on' : ''}`} onClick={() => open('coverage')}><Icon name="store" size={18} /> Coverage</button>
            <button className={`nav ${page === 'setup' ? 'on' : ''}`} onClick={() => open('setup')}><Icon name="sliders" size={18} /> Project setup</button>
            <h2>Test runs</h2>
            {runs.length > 0 ? (
              <ul>
                {runs.map((r) => (
                  <li key={r.id}>
                    <button className={r.id === page ? 'on' : ''} aria-current={r.id === page || undefined} title={r.inputs.command} onClick={() => open(r.id)}>
                      {r.status === 'running' ? <i className="spinner" /> : <i className={`dot ${r.status}`} />}
                      <span className="run-command">{shortCommand(r.inputs.command)}</span>
                      <span className="run-meta">{r.inputs.core}, {started(r.created)}, {STATUS[r.status].toLowerCase()}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : <p className="empty">Runs of this project are listed here.</p>}
          </nav>
        )}

        <main className="panel">
          {!online && <p className="banner">Connection to the harness lost. Trying again…</p>}
          {error && <p className="banner" role="alert">{error} <button className="link" onClick={() => setError('')}>Dismiss</button></p>}
          {project && run && (
            <header className="panel-head">
              <h1 title={run.inputs.command}><span>Run {run.id}</span> {run.inputs.command}</h1>
              <RunStatus run={run} />
              {run.status === 'running' ? (
                <StopButton key={run.id} run={run} step={events.findLast((e) => e.kind === 'start')?.step ?? ''} onError={fail} />
              ) : (
                <button className="plain" onClick={() => {
                  const { command, core, picked } = run.inputs
                  edit(project.id, { inputs: {
                    command, core, driver: picked?.driver ?? project.inputs.driver, tester: picked?.tester ?? project.inputs.tester,
                    device: picked?.device || project.inputs.device,
                  } })
                  open('new')
                }}>Use again</button>
              )}
            </header>
          )}
          <div className="content">
            {!project && (
              <Home
                state={state}
                version={imports}
                onOpen={(p) => go({ project: p.id, page: state.runs.some((r) => r.project_id === p.id) || !Object.values(setupLacks(p)).some(Boolean) ? 'new' : 'setup' })}
                onCreated={(id) => loadProjects().then(() => go({ project: id, page: 'setup' }), fail)}
              />
            )}
            {project && run && <RunView key={run.id} steps={state.steps} run={run} events={events} onCoverage={() => open('coverage')} />}
            {project && page === 'coverage' && <Coverage key={project.id} project={project} version={imports} onSetup={() => open('setup', 'axf')} />}
            {project && page === 'setup' && (
              <Setup
                key={project.id}
                project={project}
                first={place?.section ?? null}
                canPick={state.can_pick}
                runs={runs.length}
                onSettings={(settings) => edit(project.id, { settings })}
                onNewRun={() => open('new')}
                onRemoved={() => loadProjects().then(() => go(null), fail)}
              />
            )}
            {project && page === 'new' && (
              <NewRun
                project={project}
                demo={state.demo}
                active={active ? { id: active.id, elsewhere } : null}
                problems={problems}
                devices={devices}
                onChange={(inputs) => edit(project.id, { inputs })}
                onStart={() => { setError(''); api<{ id: number }>('POST', `projects/${project.id}/runs`, project.inputs).then(({ id }) => open(id), fail) }}
                onSetup={(section) => open('setup', section)}
                onActive={openActive}
              />
            )}
          </div>
        </main>
      </div>
    </div>
  )
}

/** During the recording, Stop ends the test and keeps what was recorded. In any other step it gives the run up. */
function StopButton({ run, step, onError }: { run: Run; step: string; onError: (e: Error) => void }) {
  const [stopping, setStopping] = useState<string | null>(null)
  const recording = step === 'record' && !run.simulated
  const stop = () => {
    if (step === 'export' && !run.simulated && !confirm('Stop the export? The recording is lost if its coverage has not been exported yet.')) return
    setStopping(step)
    api('POST', `runs/${run.id}/stop`).catch((e: Error) => { setStopping(null); onError(e) })
  }
  return (
    <button className="stop" disabled={stopping === step} onClick={stop} title={recording ? 'Ends the test and keeps the coverage recorded so far' : 'Ends this run'}>
      {stopping === step ? 'Stopping…' : recording ? 'Stop recording' : 'Stop'}
    </button>
  )
}

function RunStatus({ run }: { run: Run }) {
  const [, tick] = useState(0)
  useEffect(() => {
    if (run.finished) return
    const timer = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(timer)
  }, [run.finished])
  return (
    <span className="run-status">
      <span className={`status ${run.status}`}>{STATUS[run.status]}</span> {duration((run.finished ?? Date.now() / 1000) - run.created)}
    </span>
  )
}
