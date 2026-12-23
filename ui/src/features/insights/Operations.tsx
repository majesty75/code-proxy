import { Metric } from '../../components/ui'
import type { Baseline, Insights } from '../../lib/api'
import { duration, share } from '../../lib/run'
import { count, effort, money, noun } from '../runs/metrics'

/** The figures of the project. Each tile names the counts behind it, and shows a dash without them. */
export function Operations({ data, baseline }: { data: Insights; baseline: Baseline }) {
  const { captures, closures, board, repeat, exclusions, diagnosis, cost } = data.operations
  const reviewed = data.quality.reviewed
  const saved = effort(baseline, reviewed)
  return (
    <div className="metrics rows">
      <Metric
        label="Est. effort saved"
        value={saved === null ? '—' : saved.toFixed(1) + ' h'}
        detail={saved === null ? 'Needs stage times and reviews' : noun(reviewed, 'reviewed gap')}
      />
      <Metric
        label="Clean captures"
        value={share(captures.clean, captures.attempts)}
        detail={captures.clean + ' of ' + noun(captures.attempts, 'attempt')}
      />
      <Metric
        label="Gaps closed by runs"
        value={closures.closed}
        detail={
          closures.verified + ' with passing test checks · ' + closures.critical + ' of high importance'
        }
      />
      <Metric
        label="Time to diagnosis"
        value={diagnosis.median_minutes === null ? '—' : duration(diagnosis.median_minutes * 60)}
        detail={
          diagnosis.runs
            ? 'Median from start to first finding · ' + noun(diagnosis.runs, 'run')
            : 'No run with triage yet'
        }
      />
      <Metric
        label="Cost per reviewed gap"
        value={(cost.partial && cost.per_gap !== null ? '≥ ' : '') + money(cost.per_gap, cost.currency)}
        detail={
          cost.total === null
            ? 'Needs prices and token receipts'
            : money(cost.total, cost.currency) + ' for tokens in all'
        }
      />
      <Metric
        label="New lines per board hour"
        value={board.hours ? count(Math.round(board.lines / board.hours)) : '—'}
        detail={
          board.runs
            ? count(board.lines) + ' lines in ' + board.hours.toFixed(1) + ' h · ' + noun(board.runs, 'run')
            : 'No timed runs yet'
        }
      />
      <Metric
        label="Repeatability"
        value={share(repeat.confirmed, repeat.reached)}
        detail={count(repeat.confirmed) + ' of ' + count(repeat.reached) + ' reached lines seen twice'}
      />
      <Metric
        label="False exclusions"
        value={share(exclusions.contradicted, exclusions.decided)}
        detail={
          exclusions.contradicted + ' of ' + exclusions.decided + ' “cannot be tested” findings were reached'
        }
      />
    </div>
  )
}
