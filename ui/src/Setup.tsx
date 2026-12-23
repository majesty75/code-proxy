import { useEffect, useState, type ChangeEvent, type ReactNode } from 'react'
import { api, CORES, upload, type Core, type Hit, type Image, type Indexed, type Kind, type Project, type Settings, type StoredFile } from './api'
import { Icon } from './Icon'
import { PathInput } from './PathInput'
import { coreLacks, SECTIONS, setupLacks, type Section } from './project'
import { bytes } from './run'

const IMAGES: { id: Image; cores: string }[] = [
  { id: 'H', cores: 'H0 and H1' },
  { id: 'F', cores: 'F' },
  { id: 'M', cores: 'M' },
]
const folder = (path: string) => path.replace(/[\\/][^\\/]*$/, '')
const count = (n?: number) => (n ?? 0).toLocaleString('en')
const day = (ts: number) => new Date(ts * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false })

const scrollTo = (section: Section) => document.getElementById(`setup-${section}`)?.scrollIntoView()

/** Everything a project needs before it can record, from top to bottom. */
export function Setup({ project, first, canPick, runs, onSettings, onNewRun, onRemoved }: {
  project: Project
  /** Section to start at. */
  first: Section | null
  canPick: boolean
  /** How many runs this project has. */
  runs: number
  onSettings: (settings: Settings) => void
  onNewRun: () => void
  onRemoved: () => void
}) {
  const [error, setError] = useState('')
  const lacks = setupLacks(project)
  useEffect(() => { if (first) scrollTo(first) }, [first])
  const remove = () => {
    const also = runs ? ` and its ${runs === 1 ? 'test run' : `${runs} test runs`}` : ''
    if (!confirm(`Remove ${project.name}${also} from the harness, together with its coverage? Your source code and the files saved by the runs stay on disk.`)) return
    api('DELETE', `projects/${project.id}`).then(onRemoved, (e: Error) => setError(e.message))
  }
  const part = (id: Section, about: ReactNode, body: ReactNode) => {
    const n = SECTIONS.findIndex((s) => s.id === id)
    return (
      <section className="setup-part" id={`setup-${id}`} aria-label={SECTIONS[n].title}>
        <h3><Mark n={n + 1} done={!lacks[id]} /> {SECTIONS[n].title}</h3>
        {about && <p className="lead">{about}</p>}
        {body}
      </section>
    )
  }
  return (
    <div className="config setup">
      <h2>Project setup</h2>
      <nav className="setup-nav" aria-label="Parts of the setup">
        {SECTIONS.map((s, i) => (
          <button key={s.id} title={lacks[s.id] || 'Complete'} onClick={() => scrollTo(s.id)}><Mark n={i + 1} done={!lacks[s.id]} /> {s.title}</button>
        ))}
      </nav>
      {part('source', '', <><Source project={project} canPick={canPick} />{(project.sources || project.tester_sources) && <SourceSearch project={project} />}</>)}
      {part('axf', 'Add the AXF of every core you want to record. The harness keeps its own copy.', <Axfs project={project} />)}
      {part('trace32', <>Each core has its own script and its own TRACE32. The launch command must turn on the Remote API on the port next to it, with <code>--t32-api-rcl=TCP:port</code> or in its config file. Use full paths. Every open TRACE32 is closed when a run starts.</>,
        <Cores project={project} canPick={canPick} onChange={onSettings} />)}
      {part('files', 'Add as many as you like. You pick one of each for every run.', (
        <div className="two">
          <Files kind="driver" title="Drivers" hint="Kernel module, .ko" project={project} />
          <Files kind="tester" title="Testers" hint="UfsTester binary" project={project} />
        </div>
      ))}
      {part('recording', '', <RecordingSettings settings={project.settings} canPick={canPick} onChange={onSettings} />)}
      {error && <p className="problem" role="alert">{error}</p>}
      <footer>
        <button className="primary" onClick={onNewRun}>New test run</button>
        <button className="plain danger" onClick={remove}>Remove project</button>
      </footer>
    </div>
  )
}

const Mark = ({ n, done }: { n: number; done: boolean }) => (
  <span className={`mark ${done ? 'done' : ''}`}>{done ? <Icon name="check" size={12} /> : n}</span>
)

/** A button that picks a file, uploads it and also accepts a dropped file. */
function Drop({ project, kind, image, text }: { project: number; kind: Kind; image?: Image; text: string }) {
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const [error, setError] = useState('')
  const send = async (file?: File) => {
    if (!file) return
    setBusy(true)
    setError('')
    try {
      await upload(project, kind, file, image)
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }
  return (
    <>
      <label
        className={`drop ${over ? 'over' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (!busy) send(e.dataTransfer.files[0]) }}
      >
        <input type="file" disabled={busy} onChange={(e: ChangeEvent<HTMLInputElement>) => { send(e.target.files?.[0]); e.target.value = '' }} />
        {busy ? <><i className="spinner" /> Copying…</> : text}
      </label>
      {error && <p className="problem">{error}</p>}
    </>
  )
}

function Files({ project, kind, title, hint }: { project: Project; kind: Kind; title: string; hint: string }) {
  const [error, setError] = useState('')
  const list = project.files.filter((f) => f.kind === kind)
  const fail = (e: Error) => setError(e.message)
  return (
    <section className="files">
      <h4>{title}</h4>
      <Drop project={project.id} kind={kind} text={`Drop a file or click to choose. ${hint}`} />
      {error && <p className="problem">{error}</p>}
      <ul>
        {list.map((f) => (
          <li key={f.id}>
            <input
              aria-label={`Label of ${f.name}`}
              defaultValue={f.label}
              onBlur={(e) => e.target.value !== f.label && api('PUT', `files/${f.id}`, { label: e.target.value }).catch(fail)}
              onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
            />
            <button className="plain" onClick={() => confirm(`Remove ${f.label} from this project? Your original file stays.`) && api('DELETE', `projects/${project.id}/files/${f.id}`).catch(fail)}>Remove</button>
            <p>{f.name}, {bytes(f.size)}, added {day(f.added)}, <code title={f.sha256}>{f.sha256.slice(0, 10)}</code></p>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Saved with a button, because a new source folder is indexed right away. */
function Source({ project: p, canPick }: { project: Project; canPick: boolean }) {
  const [name, setName] = useState(p.name)
  const [root, setRoot] = useState(p.source_root)
  const [tester, setTester] = useState(p.tester_root)
  const [error, setError] = useState('')
  const send = (method: string, path: string, body?: unknown) => api(method, path, body).then(() => setError(''), (e: Error) => setError(e.message))
  const changed = name.trim() !== p.name || root !== p.source_root || tester !== p.tester_root
  return (
    <form className="card form" onSubmit={(e) => { e.preventDefault(); send('PUT', `projects/${p.id}`, { name, source_root: root, tester_root: tester }) }}>
      <label className="field">
        <span>Project name</span>
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <PathInput label="Source code root folder. It stays in place and is only read" canPick={canPick} value={root} placeholder="C:\release\01_SRC" onChange={setRoot} />
      <PathInput label="UfsTester source folder, optional. It shows which tests exist when gaps are explained. Also only read" canPick={canPick} value={tester} placeholder="C:\release\UfsTester" onChange={setTester} />
      {changed && (
        <div className="row">
          <button className="primary">Save</button>
          <button type="button" className="plain" onClick={() => { setName(p.name); setRoot(p.source_root); setTester(p.tester_root) }}>Undo</button>
        </div>
      )}
      {error && <p className="problem" role="alert">{error}</p>}
      <div className={`prepare ${p.state}`}>
        {p.state === 'preparing' && <><i className="spinner" /> {p.progress}</>}
        {p.state === 'failed' && <><i className="dot failed" /> {p.problem}</>}
        {p.state === 'ready' && p.sources && (
          <>
            <i className="dot done" /> <InIndex what="Source" found={p.sources} />
            {p.tester_sources && <><i className="dot done" /> <InIndex what="UfsTester" found={p.tester_sources} /></>}
            <span>Indexed {day(p.prepared_at!)}</span>
          </>
        )}
        {p.state !== 'preparing' && <button type="button" className="link" title="Use after the source code has changed" onClick={() => send('POST', `projects/${p.id}/prepare`)}>Index again</button>}
      </div>
    </form>
  )
}

const InIndex = ({ what, found }: { what: string; found: Indexed }) => (
  <span title={found.skipped.join('\n')}>
    {what} files: {count(found.files)}, functions: {count(found.functions)}
    {found.skipped.length > 0 && `, ${found.skipped.length === 20 ? '20 or more' : found.skipped.length} files skipped`}
  </span>
)

function Axfs({ project: f }: { project: Project }) {
  const [error, setError] = useState('')
  const images = IMAGES.filter((i) => f.axfs[i.id])
  const remove = (image: Image, file: StoredFile) =>
    confirm(`Remove ${file.name}? The coverage of ${IMAGES.find((i) => i.id === image)!.cores} is hidden until you add the same file again.`)
    && api('DELETE', `projects/${f.id}/files/${file.id}`).then(() => setError(''), (e: Error) => setError(e.message))
  return (
    <>
      <div className="slots">
        {IMAGES.map((i) => {
          const file = f.axfs[i.id]
          return (
            <div key={i.id} className="slot">
              <span>{i.id} AXF, core {i.cores}</span>
              {file
                ? <p><b>{file.name}</b> {bytes(file.size)} <button type="button" className="link" onClick={() => remove(i.id, file)}>Remove</button></p>
                : <Drop project={f.id} kind="axf" image={i.id} text="Drop or choose" />}
            </div>
          )
        })}
      </div>
      {error && <p className="problem" role="alert">{error}</p>}
      {images.length > 0 && <div className="card">
      <table>
        <thead><tr><th>AXF</th><th>Code</th><th>Data</th><th>Functions</th><th>Lines with code</th><th>Overlay ranges</th><th>Source files found</th></tr></thead>
        <tbody>
          {images.map((i) => {
            const { stats, name } = f.axfs[i.id]!
            const match = f.matches[i.id]
            return (
              <tr key={i.id}>
                <th scope="row" title={name}>{i.id} <span>{name}</span></th>
                {stats ? (
                  <>
                    <td>{bytes(stats.sizes.code)}</td>
                    <td>{bytes(stats.sizes.read_only + stats.sizes.read_write + stats.sizes.zero_init)}</td>
                    <td>{count(stats.functions)}</td>
                    <td>{count(stats.source_lines)}</td>
                    <td title={stats.overlays.map((o) => `0x${o.start.toString(16).toUpperCase()}: ${o.regions.join(', ')}`).join('\n')}>{stats.overlays.length}</td>
                    <td className={match && match.found < match.total ? 'warn' : ''} title={match && [...match.missing, ...match.ambiguous].join('\n')}>
                      {match ? `${count(match.found)} of ${count(match.total)}` : '–'}
                    </td>
                  </>
                ) : <td colSpan={6}>{f.state === 'preparing' ? 'Not read yet' : 'Not available'}</td>}
              </tr>
            )
          })}
        </tbody>
      </table>
      </div>}
    </>
  )
}

function SourceSearch({ project }: { project: Project }) {
  const [picked, setPicked] = useState<'firmware' | 'tester'>('firmware')
  const both = project.sources && project.tester_sources
  const code = both ? picked : project.sources ? 'firmware' : 'tester'
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<Hit[] | null>(null)
  const [error, setError] = useState('')
  const search = () =>
    api<Hit[]>('GET', `projects/${project.id}/search?${new URLSearchParams({ q: query, limit: '6', code })}`)
      .then((found) => { setHits(found); setError('') }, (e: Error) => setError(e.message))
  return (
    <div className="source-search">
      <form className="path" onSubmit={(e) => { e.preventDefault(); search() }}>
        {both && (
          <select aria-label="Where to search" value={code} onChange={(e) => { setPicked(e.target.value as typeof picked); setHits(null) }}>
            <option value="firmware">Source code</option>
            <option value="tester">UfsTester</option>
          </select>
        )}
        <input aria-label="Search the source" value={query} placeholder="Try the search the triage agent uses, for example: unmap region" onChange={(e) => setQuery(e.target.value)} />
        <button className="plain" disabled={!query.trim()}>Search</button>
      </form>
      {error && <p className="problem">{error}</p>}
      {hits?.length === 0 && <p className="empty">Nothing found</p>}
      {hits?.map((h) => (
        <details key={`${h.file}:${h.first}`}>
          <summary><b>{h.name || 'Declarations'}</b> <span>{h.file}:{h.first}–{h.last}</span></summary>
          <pre>{h.text}</pre>
        </details>
      ))}
    </div>
  )
}

const number = (min: number, max: number, set: (n: number) => void) => ({
  type: 'number', min, max,
  onChange: (e: ChangeEvent<HTMLInputElement>) => {
    const n = e.target.valueAsNumber
    if (Number.isInteger(n) && n >= min && n <= max) set(n)
  },
})

function Cores({ project, canPick, onChange }: { project: Project; canPick: boolean; onChange: (settings: Settings) => void }) {
  const { settings, cmm_problems } = project
  const change = (c: Core, values: Partial<Settings['cores'][Core]>) =>
    onChange({ ...settings, cores: { ...settings.cores, [c]: { ...settings.cores[c], ...values } } })
  return (
    <div className="two">
      {CORES.map(({ id: c }) => {
        const { cmm, launch, port } = settings.cores[c]
        const lacks = coreLacks(project, c)
        return (
          <fieldset key={c} className="card form">
            <legend>Core {c} <small className={lacks ? 'lacks' : 'ready'}>{lacks || 'Ready'}</small></legend>
            <PathInput label={`CMM script that attaches to ${c} and sets up ETM`} kind="cmm" value={cmm} canPick={canPick} placeholder={`C:\\t32\\attach_${c}.cmm`} onChange={(path) => change(c, { cmm: path })} />
            {cmm && <p className={cmm_problems[c] ? 'problem' : 'note'}>{cmm_problems[c] || `Runs in ${folder(cmm)}, so files next to it are found.`}</p>}
            <div className="pair">
              <label className="field">
                <span>TRACE32 launch command</span>
                <input value={launch} spellCheck={false} placeholder="C:\T32\bin\windows64\t32marm.exe -c C:\T32\config.t32" onChange={(e) => change(c, { launch: e.target.value })} />
              </label>
              <label className="field port">
                <span>API port</span>
                <input defaultValue={port} {...number(1, 65535, (n) => change(c, { port: n }))} />
              </label>
            </div>
          </fieldset>
        )
      })}
    </div>
  )
}

const FORMATS = [
  { id: 'xml', title: 'XML', text: 'Recommended. Everything the coverage store needs: address range, source path and branch counts for every line.' },
  { id: 'json', title: 'XML and JSON', text: 'Also writes a Gcov file with execution counts, for use in other tools. The harness only reads the XML. Counting takes extra time after each run.' },
] as const

function RecordingSettings({ settings, canPick, onChange }: { settings: Settings; canPick: boolean; onChange: (settings: Settings) => void }) {
  return (
    <>
      <fieldset className="formats">
        <legend>Coverage export format</legend>
        {FORMATS.map((f) => (
          <label key={f.id} className={settings.export_format === f.id ? 'on' : ''}>
            <input type="radio" name="format" checked={settings.export_format === f.id} onChange={() => onChange({ ...settings, export_format: f.id })} />
            <b>{f.title}</b>
            <span>{f.text}</span>
          </label>
        ))}
      </fieldset>
      <div className="two">
        <label className="field">
          <span>Test timeout in minutes. 0 means no timeout</span>
          <input defaultValue={settings.timeout_minutes} {...number(0, 1e6, (timeout_minutes) => onChange({ ...settings, timeout_minutes }))} />
        </label>
        <PathInput label="Folder for captures and exports. Empty uses the harness folder" value={settings.artifact_folder} canPick={canPick} placeholder="D:\coverage-runs" onChange={(artifact_folder) => onChange({ ...settings, artifact_folder })} />
      </div>
      <label className="check">
        <input type="checkbox" checked={settings.keep_trace} onChange={(e) => onChange({ ...settings, keep_trace: e.target.checked })} />
        <span>Save the raw trace of every run. It allows a later look at the recording in TRACE32, but can take many gigabytes after a long test.</span>
      </label>
    </>
  )
}
