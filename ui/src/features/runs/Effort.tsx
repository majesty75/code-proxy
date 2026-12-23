import { Badge, Button, Metric, Panel, Table } from '../../components/ui'
import { Bars } from '../../components/charts'
import type { Baseline, Rates, Run, Stage } from '../../lib/api'
import type { Navigate } from '../../app/navigation'
import { duration } from '../../lib/run'
import { byAgent, Composition, UsageTable } from './AgentUsage'
import { cost, count, effort, money, noun, STAGES, tokens } from './metrics'

type Props = { run: Run; baseline: Baseline; rates: Rates; reviewed: number; go: Navigate }
const minutes = (value: number | null | undefined) =>
  value == null ? 'Not measured' : value.toLocaleString() + ' min'

/** Tokens and engineering time of one run. */
export function Effort({ run: r, baseline, rates, reviewed, go }: Props) {
  const used = byAgent(r.result)
  const { usage, triage, board_seconds: board } = r.result
  const gaps = triage?.done ?? 0
  const perGap =
    used.triage?.reported && gaps ? Math.round((used.triage.input + used.triage.output) / gaps) : null
  const hours = effort(baseline, reviewed)
  return (
    <div className="stack">
      <div className="metrics">
        <Metric
          label="Model tokens"
          value={tokens(usage)}
          detail={r.simulated ? 'Simulated' : 'All agents, with retries'}
        />
        <Metric
          label="Tokens per gap"
          value={perGap === null ? '—' : (used.triage!.partial ? '≥ ' : '') + count(perGap)}
          detail={gaps ? 'Triage · ' + noun(gaps, 'classified gap') : 'No classified gaps'}
        />
        <Metric
          label="Model cost"
          value={money(cost(usage, rates), rates.currency)}
          detail={rates.input === null ? 'Enter prices on the impact page' : 'At the prices of the project'}
        />
        <Metric
          label="Est. effort saved"
          value={hours === null ? '—' : hours.toFixed(2) + ' h'}
          detail={noun(reviewed, 'reviewed gap') + ' of this run'}
        />
      </div>
      <Panel title="Tokens per agent">
        <UsageTable used={used} rates={rates} />
      </Panel>
      <Panel title="Token composition">
        <div className="pad">
          <Composition usage={usage} />
        </div>
      </Panel>
      <Panel
        title="Manual and assisted time by stage"
        action={
          <Button variant="link" onClick={() => go('impact')}>
            Edit times
          </Button>
        }
      >
        <StageTime baseline={baseline} />
        <p className="pad">
          {hours === null
            ? 'There is no estimate yet. It needs the times of every stage and a reviewed gap of this run.'
            : `(${baseline.manual} − ${baseline.assisted}) minutes × ${reviewed} reviewed gaps ÷ 60 = ${hours.toFixed(2)} hours.`}{' '}
          Time on the board{board ? ' (' + duration(board) + ')' : ''} runs unattended and is not part of it.
        </p>
      </Panel>
    </div>
  )
}

/** Minutes per reviewed gap, as measured by the team. */
export function StageTime({ baseline }: { baseline: Baseline }) {
  const stages = Object.keys(STAGES) as Stage[]
  const measured = stages.some((s) => baseline.stages[s])
  if (!measured)
    return (
      <p className="pad">
        {baseline.manual == null || baseline.assisted == null
          ? 'No times are measured yet.'
          : `Only totals are measured: ${baseline.manual} minutes by hand and ${baseline.assisted} minutes assisted.`}
      </p>
    )
  return (
    <div className="pad stack">
      <Bars
        label="Minutes per reviewed gap by stage"
        legend={[
          { label: 'By hand', series: 4 },
          { label: 'Assisted', series: 1 },
        ]}
        rows={stages.map((s) => ({
          label: STAGES[s],
          bars: [
            {
              value: baseline.stages[s]?.manual ?? null,
              text: minutes(baseline.stages[s]?.manual),
              series: 4,
            },
            {
              value: baseline.stages[s]?.assisted ?? null,
              text: minutes(baseline.stages[s]?.assisted),
              series: 1,
            },
          ],
        }))}
      />
      <Table columns={['Per reviewed gap', 'By hand', 'Assisted', 'Saved']}>
        <tr>
          <td>All stages</td>
          <td>{minutes(baseline.manual)}</td>
          <td>{minutes(baseline.assisted)}</td>
          <td>
            <Badge>
              {baseline.manual == null || baseline.assisted == null
                ? 'Unknown'
                : minutes(baseline.manual - baseline.assisted)}
            </Badge>
          </td>
        </tr>
      </Table>
    </div>
  )
}
