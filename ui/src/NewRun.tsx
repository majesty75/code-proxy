import { CORES, type Devices, type Inputs, type Problem, type Project } from './api'
import { coreLacks, type Section } from './project'

const added = (ts: number) => new Date(ts * 1000).toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' })
const SECTION: Partial<Record<Problem['field'], Section>> = { axf: 'axf', driver: 'files', tester: 'files', trace32: 'trace32' }

export function NewRun({ project, demo, active, problems, devices, onChange, onStart, onSetup, onActive }: {
  project: Project
  demo: boolean
  /** The run that is still going, and its project when that is another one. */
  active: { id: number; elsewhere?: string } | null
  problems: Problem[]
  /** Null until ADB has answered. */
  devices: Devices | null
  onChange: (inputs: Inputs) => void
  onStart: () => void
  onSetup: (section: Section) => void
  onActive: () => void
}) {
  const { inputs } = project
  const missing = problems.filter((p) => p.field !== 'command')
  const wrong = problems.find((p) => p.field === 'command')
  const blocked = active !== null || !inputs.command.trim() || (!demo && problems.length > 0)
  const start = () => !blocked && onStart()
  const option = (kind: 'driver' | 'tester') =>
    project.files.filter((f) => f.kind === kind).map((f) => ({ id: f.id, text: `${f.label} (${added(f.added)})` }))

  return (
    <form className="new-run-page" onSubmit={(e) => { e.preventDefault(); start() }}>
      <h2>New test run</h2>
      <div className="pickers">
        <Picker label="Driver" value={inputs.driver} options={option('driver')}
          onChange={(id) => onChange({ ...inputs, driver: id })} onAdd={() => onSetup('files')} />
        <Picker label="Tester" value={inputs.tester} options={option('tester')}
          onChange={(id) => onChange({ ...inputs, tester: id })} onAdd={() => onSetup('files')} />
        <DevicePicker value={inputs.device} devices={devices} onChange={(device) => onChange({ ...inputs, device })} />
      </div>

      <fieldset className="core-cards">
        <legend>Core to record</legend>
        {CORES.map((c) => {
          const lacks = coreLacks(project, c.id)
          return (
            <label key={c.id} className={c.id === inputs.core ? 'on' : ''}>
              <input type="radio" name="core" checked={c.id === inputs.core} onChange={() => onChange({ ...inputs, core: c.id })} />
              <b>{c.id}</b>
              <span>{c.does}</span>
              <small className={lacks ? 'lacks' : 'ready'}>{lacks || 'Ready'}</small>
            </label>
          )
        })}
      </fieldset>

      <label className="command">
        <span>Test command</span>
        <textarea
          rows={3}
          spellCheck={false}
          value={inputs.command}
          placeholder="./UfsTester -i tc_read tc_write"
          onChange={(e) => onChange({ ...inputs, command: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              start()
            }
          }}
        />
        {!demo && wrong && <small className="lacks">{wrong.text}</small>}
        <small>The whole command is one recording, even with several test cases in it.</small>
      </label>

      <div className="start-row">
        <button className="primary" disabled={blocked}>Start recording</button>
        {active && <p><button type="button" className="link" onClick={onActive}>Run {active.id}</button>{active.elsewhere && ` of ${active.elsewhere}`} is active. The next run can start when it ends.</p>}
        {demo && !active && <p>Simulated, so only a command is needed.</p>}
      </div>
      {missing.length > 0 && (
        <div className="todo">
          <h3>{demo ? 'A real run would also need' : 'Before you can start'}</h3>
          <ul>
            {missing.map((p) => {
              const chooseAbove = project.files.some((f) => f.kind === p.field)
              const section = chooseAbove ? undefined : SECTION[p.field]
              return <li key={p.text}>{p.text} {section && <button type="button" className="link" onClick={() => onSetup(section)}>Open setup</button>}</li>
            })}
          </ul>
        </div>
      )}
    </form>
  )
}

function Picker({ label, value, options, onChange, onAdd }: {
  label: string
  value: number | null
  options: { id: number; text: string }[]
  onChange: (id: number) => void
  onAdd: () => void
}) {
  const known = options.some((o) => o.id === value)
  return (
    <label className="field">
      <span>{label}</span>
      <select value={known ? value! : ''} onChange={(e) => (e.target.value === 'add' ? onAdd() : onChange(Number(e.target.value)))}>
        {!known && <option value="" disabled>{options.length ? 'Choose' : 'None added yet'}</option>}
        {options.map((o) => <option key={o.id} value={o.id}>{o.text}</option>)}
        <option value="add">Add or manage…</option>
      </select>
    </label>
  )
}

function DevicePicker({ value, devices, onChange }: { value: string; devices: Devices | null; onChange: (serial: string) => void }) {
  const list = devices?.devices ?? []
  const known = list.some((d) => d.serial === value)
  const empty = !devices ? 'Looking for devices…' : devices.problem ? 'ADB is not available' : list.length ? 'Choose' : 'No device connected'
  return (
    <label className="field">
      <span>ADB device</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {!value && <option value="" disabled>{empty}</option>}
        {value && !known && <option value={value} disabled>{value}{devices && !devices.problem && ' (not connected)'}</option>}
        {list.map((d) => (
          <option key={d.serial} value={d.serial} disabled={!!d.problem}>
            {d.model ? `${d.model} (${d.serial})` : d.serial}{d.problem && `: ${d.problem}`}
          </option>
        ))}
      </select>
    </label>
  )
}
