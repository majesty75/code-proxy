import { useEffect, useState } from 'react'
import { api, CORES, importCoverage, type Core, type Counts, type CoverageSummary, type FunctionPart, type FunctionRow, type Image, type LineState, type ModuleRow, type Project, type View } from './api'
import { Icon } from './Icon'
import { fileName, share } from './run'

const STATES: { id: LineState; title: string }[] = [
  { id: 'hit', title: 'Fully ran' },
  { id: 'partial', title: 'Partly ran' },
  { id: 'missed', title: 'Missed' },
  { id: 'unknown', title: 'Unknown' },
]
const VIEWS: { id: View; title: string; does: string }[] = [
  ...CORES.slice(0, 2).map((c) => ({ id: c.id, title: c.id, does: c.does })),
  { id: 'H', title: 'H0 + H1', does: 'Both cores together' },
  ...CORES.slice(2).map((c) => ({ id: c.id, title: c.id, does: c.does })),
]
type Summaries = Record<View, CoverageSummary | null>
const count = (n: number) => n.toLocaleString('en')
const day = (ts: number) => new Date(ts * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false })
const lines = (n: number) => `${count(n)} ${n === 1 ? 'line' : 'lines'}`
const ran = (c: Counts) => c.hit + c.partial
const all = (c: Counts) => ran(c) + c.missed + c.unknown

/** Loads path again whenever it or version changes. Shows the old answer until the new one is there. */
function useLoad<T>(path: string | null, version: number | string): { data: T | null; error: string } {
  const [state, setState] = useState<{ data: T | null; error: string }>({ data: null, error: '' })
  useEffect(() => {
    if (!path) return
    let stale = false
    api<T>('GET', path).then((data) => !stale && setState({ data, error: '' }), (e: Error) => !stale && setState((old) => ({ ...old, error: e.message })))
    return () => { stale = true }
  }, [path, version])
  return state
}

export function Coverage({ project, version, onSetup }: {
  project: Project
  /** Changes when an import was added or removed. */
  version: number
  onSetup: () => void
}) {
  const [picked, setPicked] = useState<View | null>(null)
  const [importing, setImporting] = useState(false)
  const [failed, setFailed] = useState('')
  const base = `projects/${project.id}/coverage`
  const views = VIEWS.filter((v) => project.axfs[v.id[0] as Image])
  const { data, error } = useLoad<Summaries>(views.length ? base : null, `${version} ${views.length}`)
  if (!views.length) {
    return (
      <div className="config coverage">
        <h2>Coverage</h2>
        <p className="lead">Coverage is matched against the AXF files of this project. <button className="link" onClick={onSetup}>Add one first</button></p>
      </div>
    )
  }
  const view = picked ?? views.find((v) => data?.[v.id])?.id ?? views[0].id
  const summary = data?.[view]
  return (
    <div className="config coverage">
      <header>
        <h2>Coverage</h2>
        <button className="plain" aria-expanded={importing} onClick={() => setImporting(!importing)}>Import an export</button>
      </header>
      {importing && <Import project={project} onDone={(core) => { setImporting(false); setPicked(core) }} />}
      {(error || failed) && <p className="problem" role="alert">{error || failed}</p>}
      <div className="views" role="tablist" aria-label="Core">
        {views.map(({ id, title, does }) => {
          const s = data?.[id]
          return (
            <button key={id} role="tab" aria-selected={id === view} onClick={() => setPicked(id)}>
              <b>{title}</b><span>{does}</span>
              <strong>{s ? share(ran(s), all(s)) : '–'}</strong>
              {s ? <Meter counts={s} /> : <span className="meter none" />}
              <small>{s ? `${count(ran(s))} of ${lines(all(s))}` : data && 'Nothing recorded'}</small>
            </button>
          )
        })}
      </div>
      {data && !summary && (
        <p className="lead">No coverage for {view} yet. Runs on {view === 'H' ? 'H0 or H1' : view} add it here. You can also import an XML file that TRACE32 wrote with <code>COVerage.EXPORT.ListLine</code>.</p>
      )}
      {summary && <Totals summary={summary} />}
      {summary && <Tree key={view} base={`${base}/${view}`} version={version} summary={summary} />}
      {summary && <Recordings summary={summary} onError={setFailed} />}
    </div>
  )
}

/** Coverage per core in a few words, for the project list. */
export function CoverageBrief({ project, version }: { project: Project; version: number }) {
  const { data } = useLoad<Summaries>(`projects/${project.id}/coverage`, version)
  return (
    <dl className="brief" aria-label="Coverage per core">
      {CORES.map(({ id }) => {
        const s = data?.[id]
        return <div key={id}><dt>{id}</dt><dd>{s ? share(ran(s), all(s)) : '–'}</dd>{s ? <Meter counts={s} /> : <span className="meter none" />}</div>
      })}
    </dl>
  )
}

const Meter = ({ counts }: { counts: Counts }) => (
  <span className="meter" aria-hidden="true">
    {STATES.map((s) => counts[s.id] > 0 && <i key={s.id} className={s.id} style={{ flexGrow: counts[s.id] }} title={`${s.title}: ${lines(counts[s.id])}`} />)}
  </span>
)

function Totals({ summary: s }: { summary: CoverageSummary }) {
  const missing = Object.entries(s.cores).filter(([, state]) => state !== 'complete').map(([core]) => core)
  return (
    <section className="totals" aria-label="Total">
      <dl>
        {STATES.map(({ id, title }) => <div key={id}><dt><i className={id} /> {title}</dt><dd>{count(s[id])}</dd></div>)}
        {s.ways > 0 && <div><dt>Branch directions seen</dt><dd>{share(s.ways_seen, s.ways)}</dd></div>}
      </dl>
      {s.why.recording > 0 && <p className="note">{lines(s.why.recording)} did not run, but count as missed only after a complete recording on {missing.join(' and ')}.</p>}
      {s.why.overlay > 0 && <p className="note">{lines(s.why.overlay)} share addresses with another overlay, so hits there cannot be trusted yet.</p>}
    </section>
  )
}

type Sort = 'name' | 'partial' | 'missed' | 'unknown'
interface TreeContext { base: string; version: number; query: string; sort: Sort; gapsOnly: boolean; runs: Map<number, string> }

/** The server sorts by name, and this keeps that order between equals. */
const sorted = <T extends Counts>(rows: T[], by: Sort) => (by === 'name' ? rows : [...rows].sort((a, b) => b[by] - a[by]))

function Tree({ base, version, summary }: { base: string; version: number; summary: CoverageSummary }) {
  const [typed, setTyped] = useState('')
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<Sort>('missed')
  const [gapsOnly, setGapsOnly] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setQuery(typed.trim()), 200)
    return () => clearTimeout(timer)
  }, [typed])
  const { data, error } = useLoad<ModuleRow[]>(`${base}?${new URLSearchParams({ q: query })}`, version)
  const context: TreeContext = { base, version, query, sort, gapsOnly, runs: new Map(summary.runs.map((r) => [r.id, r.name])) }
  const head = (id: Sort, title: string) => (
    <th aria-sort={sort === id ? (id === 'name' ? 'ascending' : 'descending') : undefined}><button onClick={() => setSort(id)}>{title}</button></th>
  )
  return (
    <section className="card tree" aria-label="Modules, functions and lines">
      <header>
        <input aria-label="Find a module or function" placeholder="Find a module or function" value={typed} onChange={(e) => setTyped(e.target.value)} />
        <label className="check"><input type="checkbox" checked={gapsOnly} onChange={(e) => setGapsOnly(e.target.checked)} /> Show only lines with gaps</label>
      </header>
      {error && <p className="problem" role="alert">{error}</p>}
      <table>
        <thead><tr>{head('name', 'Module, function, line')}<th>Ran</th><th /><th>Lines</th>{head('partial', 'Partly')}{head('missed', 'Missed')}{head('unknown', 'Unknown')}<th title="Share of the directions of all conditional branches that were seen">Branches</th></tr></thead>
        {data && sorted(data, sort).map((m) => <Module key={m.name} row={m} context={context} />)}
      </table>
      {data && !data.length && <p className="empty">Nothing found</p>}
    </section>
  )
}

function Row({ row, name, detail, level, open, onToggle }: { row: Counts & { ways: number; ways_seen: number }; name: string; detail?: string; level: string; open: boolean; onToggle: () => void }) {
  return (
    <tr className={level}>
      <th><button aria-expanded={open} title={name} onClick={onToggle}><Icon name="next" size={14} /> <span>{name}</span>{detail && <small>{detail}</small>}</button></th>
      <td>{share(ran(row), all(row))}</td>
      <td><Meter counts={row} /></td>
      <td>{count(all(row))}</td><td>{count(row.partial)}</td><td>{count(row.missed)}</td><td>{count(row.unknown)}</td>
      <td>{share(row.ways_seen, row.ways)}</td>
    </tr>
  )
}

function Module({ row, context }: { row: ModuleRow; context: TreeContext }) {
  const [open, setOpen] = useState(false)
  const query = new URLSearchParams({ module: row.name, q: context.query })
  const { data, error } = useLoad<FunctionRow[]>(open ? `${context.base}/functions?${query}` : null, context.version)
  return (
    <tbody>
      <Row row={row} name={row.name || 'No module'} detail={`${count(row.functions)} ${row.functions === 1 ? 'function' : 'functions'}`} level="module" open={open} onToggle={() => setOpen(!open)} />
      {open && error && <tr><td colSpan={8} className="problem">{error}</td></tr>}
      {open && data && sorted(data, context.sort).map((f) => <Function key={`${f.entry} ${f.name}`} module={row.name} row={f} context={context} />)}
    </tbody>
  )
}

function Function({ module, row, context }: { module: string; row: FunctionRow; context: TreeContext }) {
  const [open, setOpen] = useState(false)
  const query = new URLSearchParams({ module, function: row.name, entry: String(row.entry) })
  const { data, error } = useLoad<FunctionPart[]>(open ? `${context.base}/lines?${query}` : null, context.version)
  return (
    <>
      <Row row={row} name={row.name || 'Outside functions'} level="function" open={open} onToggle={() => setOpen(!open)} />
      {open && (error || data) && (
        <tr className="lines"><td colSpan={8}>
          {error ? <p className="problem">{error}</p> : data!.map((part, i) => <Part key={i} part={part} context={context} />)}
        </td></tr>
      )}
    </>
  )
}

function Part({ part, context }: { part: FunctionPart; context: TreeContext }) {
  const shown = context.gapsOnly ? part.lines.filter((l) => l.gap) : part.lines
  return (
    <>
      <p className="where" title={part.path || part.file}>{!part.own && 'Inlined from '}{fileName(part.file)}{!part.path && ', source file not found'}</p>
      {part.changed && <p className="problem">This source file is shorter than the coverage. The source folder does not match the AXF.</p>}
      {!shown.length && <p className="where">No gaps here</p>}
      <ol className="code">
        {shown.map((l) => (
          <li key={l.line} className={l.state} title={l.runs?.length ? `Ran in ${l.runs.map((r) => context.runs.get(r)).join(', ')}` : undefined}>
            <span>{l.line}</span><i /><code>{l.text}</code><em>{l.gap}</em>
          </li>
        ))}
      </ol>
    </>
  )
}

function Recordings({ summary, onError }: { summary: CoverageSummary; onError: (text: string) => void }) {
  return (
    <section className="card" aria-label="Imported recordings">
      <header><div><h3>Imported recordings</h3></div></header>
      <table>
        <thead><tr><th>Name</th><th>Core</th><th>Imported</th><th>Lines that ran</th><th>New lines</th><th>Recording</th><th /></tr></thead>
        <tbody>
          {summary.runs.map((r) => (
            <tr key={r.id}>
              <th title={r.name}>{r.name}</th><td>{r.core}</td><td>{day(r.added)}</td><td>{count(r.hits)}</td><td>{count(r.new)}</td>
              <td>{r.complete ? 'Complete' : 'Hits only'}</td>
              <td><button className="link" onClick={() => confirm(`Remove ${r.name} from the coverage? The totals change.`) && api('DELETE', `coverage/${r.id}`).catch((e: Error) => onError(e.message))}>Remove</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

function Import({ project, onDone }: { project: Project; onDone: (core: Core) => void }) {
  const cores = CORES.filter((c) => project.axfs[c.image])
  const [core, setCore] = useState<Core | null>(cores.length === 1 ? cores[0].id : null)
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [complete, setComplete] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const send = async () => {
    if (!file || !core) return
    setBusy(true)
    setError('')
    try {
      await importCoverage(project.id, { core, name: name.trim() || file.name, complete }, file)
      onDone(core)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <form className="card form" onSubmit={(e) => { e.preventDefault(); send() }}>
      <div className="two">
        <label className="field"><span>XML file from COVerage.EXPORT.ListLine</span><input type="file" accept=".xml" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
        <label className="field"><span>Name, for example the test command</span><input value={name} placeholder={file?.name} onChange={(e) => setName(e.target.value)} /></label>
      </div>
      <fieldset className="choice">
        <legend>Recorded core</legend>
        {cores.map((c) => <label key={c.id}><input type="radio" name="import-core" checked={c.id === core} onChange={() => setCore(c.id)} /> {c.id}</label>)}
      </fieldset>
      <label className="check">
        <input type="checkbox" checked={complete} onChange={(e) => setComplete(e.target.checked)} />
        <span>The whole test was recorded, with 0 flow errors and no FIFO overflow<small>Without this, lines that did not run stay unknown instead of missed.</small></span>
      </label>
      {error && <p className="problem" role="alert">{error}</p>}
      <div className="row"><button className="primary" disabled={!file || !core || busy}>{busy ? 'Importing…' : 'Import'}</button></div>
    </form>
  )
}
