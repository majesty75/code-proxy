import { CORES, type Core } from './api'
import { NOT_CONNECTED, PARTS, STEPS } from './harness'
import { Icon } from './Icon'
import type { Phase, Status } from './run'

/** The whole harness. Parts light up while they work and keep the last thing they said. */
export function HarnessMap({ phases, simulated, core, exportFormat, selected, onSelect }: {
  phases: Phase[]
  simulated: boolean
  core: Core
  exportFormat: string
  selected: string
  onSelect: (part: string) => void
}) {
  const missing = (part: string) => !simulated && NOT_CONNECTED.includes(part)
  const states: Record<string, Status> = {}
  const latest: Record<string, { step: string; text: string }> = {}
  let current = ''
  for (const phase of phases) {
    for (const s of phase.steps) {
      if (s.status === 'idle') continue
      if (s.status === 'active') current = s.id
      for (const part of STEPS[s.id].parts) if (!missing(part)) states[part] = s.status
    }
    for (const e of phase.events) if (e.node) latest[e.node] = { step: e.step, text: e.text }
  }
  const busy = (...parts: string[]) => parts.every((p) => states[p] === 'active')

  const unit = (id: string) => {
    const part = PARTS[id]
    const state = states[id] ?? 'idle'
    const line = latest[id]
    // A line of an earlier step would be misleading while the part works on a new one.
    const text = line && (state !== 'active' || line.step === current) ? line.text : missing(id) ? 'Not connected yet' : part.hint
    return (
      <button key={id} className={`unit ${state} ${part.later || missing(id) ? 'later' : ''}`} aria-pressed={selected === id} title={text} onClick={() => onSelect(selected === id ? '' : id)}>
        {id === 'device' ? (
          <span className="chip">{CORES.map((c) => <b key={c.id} className={c.id === core ? 'on' : ''}>{c.id}</b>)}</span>
        ) : (
          <span className="unit-icon"><Icon name={part.icon} size={19} /></span>
        )}
        <span className="unit-body">
          <span className="unit-title">{part.title}</span>
          <span className="unit-text">{text}</span>
        </span>
        <span className="unit-mark" aria-label={state}>
          {state === 'done' && <Icon name="check" size={13} />}
          {state === 'failed' && <Icon name="cross" size={13} />}
        </span>
      </button>
    )
  }

  return (
    <div className="map">
      <section className="zone bench" aria-label="Test bench">
        <h3>Test bench</h3>
        <div>
          {unit('tester')}
          <Track live={busy('tester', 'host')} />
          {unit('host')}
          <Track live={busy('host', 'device')} />
          {unit('device')}
          <Track live={busy('device', 'powertrace')} />
          {unit('powertrace')}
          <Track live={busy('powertrace', 'trace32')} />
          {unit('trace32')}
        </div>
      </section>

      <div className={`bend ${busy('trace32', 'store') ? 'live' : ''}`} aria-hidden="true">
        <span className="bend-right" /><span className="bend-left" />
        <span className="bend-dots"><i /><i /><i /></span>
        <em>{exportFormat} export</em>
      </div>

      <section className="zone evidence" aria-label="Evidence">
        <h3>Evidence</h3>
        <div>{unit('store')}{unit('elf')}{unit('code')}</div>
      </section>
      <Track live={busy('store', 'llm')} />
      <section className="zone agents" aria-label="Agents">
        <h3>Agents</h3>
        <div>
          {unit('orchestrator')}
          <span className="links">
            <Track down live={busy('orchestrator', 'coverage')} /><Track down live={busy('orchestrator', 'triage')} /><Track down live={false} />
          </span>
          {unit('coverage')}{unit('triage')}{unit('writer')}
          <span className="links">
            <Track down live={busy('coverage', 'llm')} /><Track down live={busy('triage', 'llm')} /><Track down live={false} />
          </span>
          {unit('llm')}
        </div>
      </section>
      <Track live={busy('results')} />
      <section className="zone result" aria-label="Result">
        <h3>Result</h3>
        <div>{unit('results')}<Track down live={busy('results', 'reviewer')} />{unit('reviewer')}</div>
      </section>
    </div>
  )
}

const Track = ({ live, down }: { live: boolean; down?: boolean }) => (
  <span className={`track ${down ? 'down' : ''} ${live ? 'live' : ''}`} aria-hidden="true"><i /><i /></span>
)
