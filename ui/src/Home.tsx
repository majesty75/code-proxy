import { useState } from 'react'
import { api, STATUS, type Project, type Run, type State } from './api'
import { CoverageBrief } from './Coverage'
import { PathInput } from './PathInput'
import { SECTIONS, setupLacks } from './project'
import { started } from './run'

/** The first level: every product is a project with its own setup, runs and coverage. */
export function Home({ state, version, onOpen, onCreated }: {
  state: State
  /** Changes when coverage was added or removed. */
  version: number
  onOpen: (project: Project) => void
  onCreated: (project: number) => void
}) {
  const [adding, setAdding] = useState(false)
  const { projects } = state
  const empty = !projects.length
  return (
    <div className="config home">
      <header>
        <h2>Projects</h2>
        {!empty && !adding && <button className="primary" onClick={() => setAdding(true)}>New project</button>}
      </header>
      {empty && <p className="lead">A project is one product. It keeps the source folder, AXF files, CMM scripts, drivers and testers together, with its own test runs and coverage.</p>}
      {(empty || adding) && <NewProject last={projects[0]} canPick={state.can_pick} onCreated={onCreated} onCancel={empty ? undefined : () => setAdding(false)} />}
      <ul className="projects">
        {projects.map((p) => (
          <li key={p.id}>
            <Card project={p} runs={state.runs.filter((r) => r.project_id === p.id)} version={version} onOpen={() => onOpen(p)} />
          </li>
        ))}
      </ul>
    </div>
  )
}

function Card({ project, runs, version, onOpen }: { project: Project; runs: Run[]; version: number; onOpen: () => void }) {
  const lacks = setupLacks(project)
  const missing = SECTIONS.map((s) => lacks[s.id]).filter(Boolean)
  const last = runs[0]
  return (
    <section className="project" aria-label={project.name}>
      <h3><button onClick={onOpen}>{project.name}</button></h3>
      <p title={project.source_root}>{project.source_root}</p>
      <CoverageBrief project={project} version={version} />
      <p className="project-state">
        {project.state === 'preparing' ? <><i className="spinner" /> {project.progress}</>
          : project.state === 'failed' ? <><i className="dot failed" /> <span>{project.problem}</span></>
            : missing.length ? <><i className="dot" /> <span>{missing.join('. ')}</span></>
              : <><i className="dot done" /> Ready to record</>}
      </p>
      <p>
        {!last ? 'No test runs yet'
          : `${runs.length} test ${runs.length === 1 ? 'run' : 'runs'}, ${last.status === 'running' ? `run ${last.id} is active` : `last ${started(last.created)}, ${STATUS[last.status].toLowerCase()}`}`}
      </p>
    </section>
  )
}

function NewProject({ last, canPick, onCreated, onCancel }: { last?: Project; canPick: boolean; onCreated: (project: number) => void; onCancel?: () => void }) {
  const [name, setName] = useState('')
  const [root, setRoot] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const create = () => {
    setBusy(true)
    api<{ id: number }>('POST', 'projects', { name, source_root: root }).then(({ id }) => onCreated(id), (e: Error) => { setError(e.message); setBusy(false) })
  }
  return (
    <form className="card form" aria-label="New project" onSubmit={(e) => { e.preventDefault(); create() }}>
      <label className="field">
        <span>Project name</span>
        <input value={name} autoFocus placeholder="V8 RC01" onChange={(e) => setName(e.target.value)} />
      </label>
      <PathInput label="Source code root folder. It stays in place and is only read" canPick={canPick} value={root} placeholder="C:\release\01_SRC" onChange={setRoot} />
      <p className="note">
        Next you add the AXF files, CMM scripts, drivers and testers.
        {last && ` The TRACE32 launch commands and recording settings start as in ${last.name}.`}
      </p>
      {error && <p className="problem" role="alert">{error}</p>}
      <div className="row">
        <button className="primary" disabled={busy || !name.trim() || !root.trim()}>Create project</button>
        {onCancel && <button type="button" className="plain" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  )
}
