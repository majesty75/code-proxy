import { useState } from 'react'
import { Button, Input, Notice, Panel, Table, Toggle } from '../../components/ui'
import { type Scores, type Settings } from '../../lib/api'
import { CAUSES, CHOSEN } from '../../lib/causes'
import { Swatch } from '../coverage/Categories'
import { useAction } from '../../lib/async'
import type { SaveSettings } from './Cores'

const factors = ['Failure impact', 'Field exposure', 'Release relevance', 'Defect history']
export function importance(weights: Scores, ratings: Scores) {
  return Math.round(weights.reduce((sum, w, i) => sum + w * ratings[i], 0) / 5)
}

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
  const [summary, setSummary] = useState(settings.summary)
  const [tests, setTests] = useState(settings.tests)
  const { pending, error, execute } = useAction()
  const total = draft.weights.reduce((a, b) => a + b, 0)
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault()
        execute(() => save({ ...settings, triage: draft, summary, tests }))
      }}
    >
      {problem && <p className="warn">{problem}</p>}
      <div className="grid">
        <Input label="Model" value={draft.model} onChange={(e) => set({ ...draft, model: e.target.value })} />
        <div className="grid">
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
            label="Gaps per run"
            type="number"
            required
            min={1}
            max={200}
            value={draft.limit || ''}
            onChange={(e) => set({ ...draft, limit: Number(e.target.value) })}
          />
        </div>
      </div>
      <Toggle checked={draft.automatic} onChange={(automatic) => set({ ...draft, automatic })}>
        Run triage after a clean capture using the configured source and model
      </Toggle>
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
          </div>
          <p>
            The macro that adds a test to the tester. The harness finds the tests by it. The agent uses the
            model above and proposes a command. A person approves and records it.
          </p>
        </div>
      </Panel>
      <Panel title="Allowed categories" action={<small>Rate each factor from 0 to 5</small>}>
        <Table columns={['Category', ...factors, 'Importance']}>
          <tr>
            <td>Weights (%)</td>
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
                  disabled={key === 'UNKNOWN'}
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
