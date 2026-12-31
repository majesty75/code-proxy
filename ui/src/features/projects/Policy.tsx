import { useState } from 'react'
import { Plus, X } from 'lucide-react'
import { Button, IconButton, Input, Notice, Panel, Table, Toggle } from '../../components/ui'
import { type Area, type Scores, type Settings } from '../../lib/api'
import { CAUSES, CHOSEN, FALLBACK } from '../../lib/causes'
import { Swatch } from '../coverage/Categories'
import { useAction } from '../../lib/async'
import type { SaveSettings } from './Cores'

const factors = ['Failure impact', 'Field exposure', 'Release relevance', 'Defect history']
export function importance(weights: Scores, ratings: Scores) {
  return Math.round(weights.reduce((sum, w, i) => sum + w * ratings[i], 0) / 5)
}

const names = (text: string) =>
  text
    .split(',')
    .map((name) => name.trim())
    .filter(Boolean)

function Ratings({
  label,
  values,
  change,
  max,
}: {
  label: string
  values: Scores
  change: (v: Scores) => void
  max: number
}) {
  return (
    <>
      {values.map((value, i) => (
        <td key={i}>
          <input
            type="number"
            aria-label={label + ' ' + factors[i]}
            min={0}
            max={max}
            required
            value={value}
            onChange={(e) => {
              const next: Scores = [...values]
              next[i] = Number(e.target.value)
              change(next)
            }}
          />
        </td>
      ))}
    </>
  )
}

/** What matters before triage, when a gap has no category yet. */
function Areas({ areas, change }: { areas: Area[]; change: (next: Area[]) => void }) {
  const put = (i: number, next: Partial<Area>) =>
    change(areas.map((area, n) => (n === i ? { ...area, ...next } : area)))
  return (
    <Panel
      title="Importance of areas"
      action={
        <Button onClick={() => change([...areas, { place: '', level: 'high' }])}>
          <Plus /> Add area
        </Button>
      }
    >
      <div className="pad stack">
        <p>
          Triage explains gaps in important files and folders first, and those in minor ones last. If several
          fit, the first one counts.
        </p>
        {areas.map((area, i) => (
          <div className="row" key={i}>
            <input
              className="mono grow"
              aria-label={'Area ' + (i + 1)}
              placeholder="Enter a file or folder"
              title="Such as recovery, or *_debug.cpp"
              required
              maxLength={200}
              value={area.place}
              onChange={(e) => put(i, { place: e.target.value })}
            />
            <select
              className="compact"
              aria-label={'Importance of area ' + (i + 1)}
              value={area.level}
              onChange={(e) => put(i, { level: e.target.value === 'high' ? 'high' : 'low' })}
            >
              <option value="high">Important</option>
              <option value="low">Minor</option>
            </select>
            <IconButton
              label={'Remove area ' + (i + 1)}
              onClick={() => change(areas.filter((_, n) => n !== i))}
            >
              <X />
            </IconButton>
          </div>
        ))}
      </div>
    </Panel>
  )
}

export function Policy({
  settings,
  save,
  problem,
}: {
  settings: Settings
  save: SaveSettings
  problem: string
}) {
  const [draft, set] = useState(settings.triage)
  const [skip, setSkip] = useState(settings.triage.skip.join(', '))
  const [summary, setSummary] = useState(settings.summary)
  const [tests, setTests] = useState(settings.tests)
  const { pending, error, execute } = useAction()
  const total = draft.weights.reduce((a, b) => a + b, 0)
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault()
        execute(() => save({ ...settings, triage: { ...draft, skip: names(skip) }, summary, tests }))
      }}
    >
      {problem && <p className="warn">{problem}</p>}
      <div className="grid">
        <Input label="Model" value={draft.model} onChange={(e) => set({ ...draft, model: e.target.value })} />
        <Input
          label="Minutes per gap"
          type="number"
          required
          min={1}
          max={240}
          value={draft.minutes || ''}
          onChange={(e) => set({ ...draft, minutes: Number(e.target.value) })}
        />
        <Input
          label="Gaps per triage"
          type="number"
          required
          min={1}
          max={200}
          value={draft.limit || ''}
          onChange={(e) => set({ ...draft, limit: Number(e.target.value) })}
        />
        <Input
          label="Gaps at the same time"
          type="number"
          required
          min={1}
          max={8}
          value={draft.parallel || ''}
          onChange={(e) => set({ ...draft, parallel: Number(e.target.value) })}
        />
      </div>
      <Toggle checked={draft.automatic} onChange={(automatic) => set({ ...draft, automatic })}>
        Run triage after a clean capture using the configured source and model
      </Toggle>
      <Panel title="Gaps worth explaining">
        <div className="pad stack">
          <p>
            Triage takes gaps next to code that ran. It leaves out functions whose callers did not run, and
            code without source. These settings leave out more.
          </p>
          <div className="grid">
            <Input
              className="mono"
              label="Skip files and folders"
              placeholder="Enter names, separated by commas"
              title="Such as vendor, *_debug.cpp"
              value={skip}
              onChange={(e) => setSkip(e.target.value)}
            />
            <Input
              label="Smallest gap in lines"
              type="number"
              required
              min={1}
              max={100}
              value={draft.smallest || ''}
              onChange={(e) => set({ ...draft, smallest: Number(e.target.value) })}
            />
          </div>
        </div>
      </Panel>
      <Areas areas={draft.areas} change={(areas) => set({ ...draft, areas })} />
      <Panel title="Summary agent">
        <div className="pad stack">
          <Toggle checked={summary.enabled} onChange={(enabled) => setSummary({ ...summary, enabled })}>
            Let the model put the result of each run into words
          </Toggle>
          <div className="grid">
            <Input
              label="Minutes per summary"
              type="number"
              required
              min={1}
              max={60}
              disabled={!summary.enabled}
              value={summary.minutes || ''}
              onChange={(e) => setSummary({ ...summary, minutes: Number(e.target.value) })}
            />
            <p>
              It uses the model above and gets no source code. The harness calculates every number and refuses
              others. Without the model, the calculated text is shown.
            </p>
          </div>
        </div>
      </Panel>
      <Panel title="Test writer agent">
        <div className="pad stack">
          <div className="grid">
            <Input
              className="mono"
              label="Test registration macro"
              placeholder="Enter macro name"
              pattern="[A-Za-z_][A-Za-z0-9_]*"
              title="Only the name, without brackets"
              value={tests.macro}
              onChange={(e) => setTests({ ...tests, macro: e.target.value.trim() })}
            />
            <Input
              label="Minutes per proposal"
              type="number"
              required
              min={1}
              max={240}
              value={tests.minutes || ''}
              onChange={(e) => setTests({ ...tests, minutes: Number(e.target.value) })}
            />
            <Input
              label="Tries per gap"
              type="number"
              required
              min={1}
              max={10}
              value={tests.tries || ''}
              onChange={(e) => setTests({ ...tests, tries: Number(e.target.value) })}
            />
          </div>
          <p>
            The macro that adds a test to the tester. The harness finds the tests by it. The agent uses the
            model above and proposes a command. A person approves and records it, or starts a loop that does
            both until the gap is closed or the tries are used up.
          </p>
        </div>
      </Panel>
      <Panel title="Allowed categories" action={<small>Rate each factor from 0 to 5</small>}>
        <Table columns={['Category', 'When it applies', ...factors, 'Importance']}>
          <tr>
            <td>Weights (%)</td>
            <td>How much each factor counts</td>
            <Ratings
              max={100}
              label="Weight"
              values={draft.weights}
              change={(weights) => set({ ...draft, weights })}
            />
            <td className={total === 100 ? 'ok' : 'bad'}>{total} / 100</td>
          </tr>
          {CHOSEN.map((key) => (
            <tr key={key}>
              <td>
                <Toggle
                  checked={draft.allowed.includes(key)}
                  disabled={key === FALLBACK}
                  onChange={(enabled) =>
                    set({
                      ...draft,
                      allowed: enabled ? [...draft.allowed, key] : draft.allowed.filter((c) => c !== key),
                    })
                  }
                >
                  <Swatch mark={key} /> {CAUSES[key].title}
                </Toggle>
              </td>
              <td className="about">
                {CAUSES[key].meaning}
                <small>{CAUSES[key].signal}</small>
              </td>
              <Ratings
                max={5}
                label={CAUSES[key].title}
                values={draft.ratings[key]}
                change={(values) => set({ ...draft, ratings: { ...draft.ratings, [key]: values } })}
              />
              <td>
                <strong>{importance(draft.weights, draft.ratings[key])}</strong> / 100
              </td>
            </tr>
          ))}
        </Table>
      </Panel>
      <Notice>{error}</Notice>
      <div className="actions">
        {total !== 100 && <span className="warn">Weights must total 100%</span>}
        <Button variant="primary" type="submit" disabled={pending || total !== 100}>
          Save policy
        </Button>
      </div>
    </form>
  )
}
