import { useState, type CSSProperties } from 'react'
import { Badge, Metric, Notice, Panel, Table } from '../../components/ui'
import { Bars } from '../../components/charts'
import type { Insights } from '../../lib/api'
import { useAction } from '../../lib/async'
import { CAUSES, CHOSEN } from '../../lib/causes'
import { share } from '../../lib/run'
import { interval, LEVELS, scorePilot, type Tally } from './pilot'

type Score = ReturnType<typeof scorePilot>
const LEVEL = { high: 'High confidence', medium: 'Medium confidence', low: 'Low confidence' }
const percent = (n: number) => Math.round(n * 100) + '%'

/** The cases behind a share, and its 95% interval. */
function measured(tally: Tally) {
  const range = interval(tally)
  if (!range) return 'No cases'
  return `${tally.correct} of ${tally.total} · 95% interval ${percent(range[0])} to ${percent(range[1])}`
}

export function Quality({ data }: { data: Insights }) {
  const { accepted, rejected, pending, confidence } = data.quality
  const { contradicted, decided } = data.operations.exclusions
  return (
    <div className="stack">
      <div className="metrics">
        <Metric
          label="Review acceptance"
          value={share(accepted, accepted + rejected)}
          detail={accepted + ' accepted · ' + rejected + ' rejected'}
        />
        <Metric label="Waiting for review" value={pending} detail="Findings of the agent" />
        <Metric
          label="High-confidence findings"
          value={confidence.high ?? 0}
          detail={(confidence.medium ?? 0) + ' medium · ' + (confidence.low ?? 0) + ' low'}
        />
        <Metric
          label="False exclusions"
          value={share(contradicted, decided)}
          detail={contradicted + ' of ' + decided + ' were reached later'}
        />
      </div>
      <Pilot />
    </div>
  )
}

function Pilot() {
  const [score, set] = useState<Score>()
  const { execute, error } = useAction()
  return (
    <>
      <Panel title="Independent accuracy" action={<Badge>Stays on this PC</Badge>}>
        <div className="pad stack">
          <label className="field">
            Adjudicated pilot JSON
            <input
              type="file"
              accept=".json"
              onChange={(e) => {
                const file = e.target.files?.[0]
                set(undefined)
                if (file) execute(async () => set(scorePilot(JSON.parse(await file.text()))))
              }}
            />
          </label>
          <Notice>{error}</Notice>
          {score ? (
            <Accuracy score={score} />
          ) : (
            <p>
              Import labels that engineers agreed on without seeing the answers of the agent. How often
              reviews accept an answer does not show how accurate it is.
            </p>
          )}
        </div>
      </Panel>
      {score && (
        <>
          <div className="split halves">
            <Panel title="Accuracy by confidence">
              <div className="pad">
                <Bars
                  label="Accuracy by confidence"
                  max={1}
                  rows={LEVELS.map((level) => ({ label: LEVEL[level], bars: [bar(score.levels[level])] }))}
                />
              </div>
            </Panel>
            <Panel title="Recall per category">
              <div className="pad">
                <Bars
                  label="Recall per category"
                  max={1}
                  rows={[...score.recall].map(([key, tally]) => ({
                    label: CAUSES[key].title,
                    bars: [bar(tally)],
                  }))}
                />
              </div>
            </Panel>
          </div>
          <Panel title="Agreement" action={<small>Rows are the reference, columns the prediction</small>}>
            <Agreement score={score} />
          </Panel>
        </>
      )}
    </>
  )
}

const bar = (tally: Tally) => ({
  value: tally.total ? tally.correct / tally.total : null,
  text: tally.total
    ? `${share(tally.correct, tally.total)} · ${tally.correct} of ${tally.total}`
    : 'No cases',
  series: 1 as const,
})

function Accuracy({ score: s }: { score: Score }) {
  const answered = s.total - s.unknown - s.failures
  return (
    <>
      <div className="metrics">
        <Metric
          label="Exact accuracy"
          value={share(s.correct, s.total)}
          detail={measured({ correct: s.correct, total: s.total })}
        />
        <Metric
          label="Accuracy when answered"
          value={share(s.correct, answered)}
          detail={s.unknown + ' unknown · ' + s.failures + ' without an answer'}
        />
        <Metric
          label="High-confidence errors"
          value={share(s.errors.length, s.high)}
          detail={s.errors.length + ' of ' + s.high}
        />
        <Metric
          label="Wrong exclusions"
          value={share(s.exclusions.wrong, s.exclusions.total)}
          detail={s.exclusions.wrong + ' of ' + s.exclusions.total + ' “cannot be tested” answers'}
        />
      </div>
      {s.errors.length > 0 && <p>Look at these high-confidence errors first: {s.errors.join(', ')}</p>}
    </>
  )
}

/** The shade is the share of the row. Every cell also has its number. */
function Agreement({ score }: { score: Score }) {
  const columns = [...CHOSEN, 'Failed']
  return (
    <Table columns={['Reference', ...CHOSEN.map((key) => CAUSES[key].title), 'No answer']}>
      {[...score.matrix].map(([reference, row]) => {
        const total = [...row.values()].reduce((a, b) => a + b, 0)
        return (
          <tr key={reference}>
            <td>{CAUSES[reference].title}</td>
            {columns.map((key) => {
              const n = row.get(key) ?? 0
              return (
                <td
                  key={key}
                  className={'heat ' + (key === reference ? 'match' : '')}
                  style={{ '--share': Math.round((45 * n) / total) + '%' } as CSSProperties}
                >
                  {n}
                </td>
              )
            })}
          </tr>
        )
      })}
    </Table>
  )
}
