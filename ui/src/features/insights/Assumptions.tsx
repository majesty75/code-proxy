import { useState } from 'react'
import { Badge, Button, Input, Notice, Panel, Table } from '../../components/ui'
import type { Baseline, Minutes, Rates, Settings, Stage } from '../../lib/api'
import { useAction } from '../../lib/async'
import { effort, STAGES } from '../runs/metrics'

type Save = (change: Partial<Settings>) => Promise<void>
const stages = Object.keys(STAGES) as Stage[]
const sides = ['manual', 'assisted'] as const
const number = (input: HTMLInputElement) => (input.value === '' ? null : input.valueAsNumber)

/** The sum of one side, or null while a stage is missing. */
function total(times: Baseline['stages'], side: keyof Minutes) {
  const values = stages.map((s) => times[s]?.[side] ?? null)
  return values.every((v) => v !== null) ? values.reduce((sum, v) => sum + v, 0) : null
}

export function StageTimes({
  baseline,
  reviewed,
  save,
}: {
  baseline: Baseline
  reviewed: number
  save: Save
}) {
  const [draft, set] = useState(baseline.stages)
  const { pending, error, execute } = useAction()
  const sums = { manual: total(draft, 'manual'), assisted: total(draft, 'assisted') }
  const empty = stages.every((s) => draft[s]?.manual == null && draft[s]?.assisted == null)
  const saved = effort(empty ? baseline : sums, reviewed)
  const changed = JSON.stringify(draft) !== JSON.stringify(baseline.stages)
  return (
    <Panel title="Measured times" action={<small>Active minutes per reviewed gap</small>}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          execute(() =>
            save({ baseline: { ...(empty ? { manual: null, assisted: null } : sums), stages: draft } }),
          )
        }}
      >
        <Table columns={['Stage', 'By hand', 'Assisted']}>
          {stages.map((stage) => (
            <tr key={stage}>
              <td>{STAGES[stage]}</td>
              {sides.map((side) => (
                <td key={side}>
                  <input
                    type="number"
                    min={0}
                    max={14400}
                    step="any"
                    className="minutes"
                    placeholder="Enter minutes"
                    aria-label={STAGES[stage] + (side === 'manual' ? ' by hand' : ' assisted')}
                    value={draft[stage]?.[side] ?? ''}
                    onChange={(e) =>
                      set({
                        ...draft,
                        [stage]: { manual: null, assisted: null, ...draft[stage], [side]: number(e.target) },
                      })
                    }
                  />
                </td>
              ))}
            </tr>
          ))}
          <tr>
            <td>All stages</td>
            {sides.map((side) => (
              <td key={side}>
                <strong>{(empty ? baseline[side] : sums[side]) ?? 'Incomplete'}</strong>
              </td>
            ))}
          </tr>
        </Table>
        <div className="pad stack">
          <p>
            {saved === null
              ? 'Measure the same kind of gap by hand and with the harness. The estimate needs every stage and a reviewed gap.'
              : `The difference over ${reviewed} reviewed gaps is ${saved.toFixed(2)} hours. It is an estimate.`}
          </p>
          <Notice>{error}</Notice>
          <div className="actions">
            <Button type="submit" variant="primary" disabled={pending || !changed}>
              Save times
            </Button>
          </div>
        </div>
      </form>
    </Panel>
  )
}

const kinds = { input: 'New input', cached: 'Cached input', output: 'Output' } as const
export function Prices({ rates, save }: { rates: Rates; save: Save }) {
  const [draft, set] = useState(rates)
  const { pending, error, execute } = useAction()
  return (
    <Panel title="Model prices" action={<small>Per million tokens</small>}>
      <form
        className="pad stack"
        onSubmit={(e) => {
          e.preventDefault()
          execute(() => save({ rates: draft }))
        }}
      >
        <div className="grid">
          <Input
            label="Currency"
            required
            pattern="[A-Z]{3}"
            maxLength={3}
            placeholder="Enter currency code"
            value={draft.currency}
            onChange={(e) => set({ ...draft, currency: e.target.value.toUpperCase() })}
          />
          {(['input', 'cached', 'output'] as const).map((key) => (
            <Input
              key={key}
              label={kinds[key]}
              type="number"
              min={0}
              step="any"
              placeholder="Enter price"
              value={draft[key] ?? ''}
              onChange={(e) => set({ ...draft, [key]: number(e.target) })}
            />
          ))}
        </div>
        <p>Costs stay unknown until all three prices are set.</p>
        <Notice>{error}</Notice>
        <div className="actions">
          <Button
            type="submit"
            variant="primary"
            disabled={pending || JSON.stringify(draft) === JSON.stringify(rates)}
          >
            Save prices
          </Button>
        </div>
      </form>
    </Panel>
  )
}

/** A forecast that is not saved. */
export function Capacity({ baseline }: { baseline: Baseline }) {
  const [volume, setVolume] = useState<number | null>(null)
  const [setup, setSetup] = useState<number | null>(null)
  const yearly = effort(baseline, volume ?? 0)
  const known = yearly !== null && setup !== null && setup >= 0 && volume !== null && volume > 0
  return (
    <Panel title="First-year capacity" action={<Badge>Forecast</Badge>}>
      <div className="pad stack">
        <div className="grid">
          <Input
            type="number"
            min={0}
            value={volume ?? ''}
            label="Comparable gaps per year"
            onChange={(e) => setVolume(number(e.target))}
          />
          <Input
            type="number"
            min={0}
            value={setup ?? ''}
            label="Onboarding hours"
            onChange={(e) => setSetup(number(e.target))}
          />
        </div>
        <h2>{known ? (yearly - setup).toFixed(1) + ' hours' : '—'}</h2>
        <p>Uses the saved times. Assisted minutes include review and rework. Board time is left out.</p>
      </div>
    </Panel>
  )
}
