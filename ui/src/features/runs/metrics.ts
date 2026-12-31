import {
  STATUS,
  type Minutes,
  type Rates,
  type Receipt,
  type Run,
  type Sample,
  type Stage,
} from '../../lib/api'
import type { Point } from '../../components/charts'
import { duration } from '../../lib/run'

export const count = (n: number) => n.toLocaleString()
export function tokens(receipt?: Receipt) {
  if (!receipt?.reported) return '—'
  return (receipt.partial ? '≥ ' : '') + count(receipt.input + receipt.output)
}
export function noun(n: number, singular: string) {
  return count(n) + ' ' + singular + (n === 1 ? '' : 's')
}

export function runTokens(rows: Run[]) {
  const available = rows.filter((r) => !r.simulated && r.result.usage?.reported)
  if (!available.length) return '—'
  const partial = rows.some(
    (r) => !r.simulated && (r.result.usage?.partial || (!r.result.usage && !!r.result.triage?.total)),
  )
  return (
    (partial ? '≥ ' : '') +
    count(available.reduce((sum, r) => sum + r.result.usage!.input + r.result.usage!.output, 0))
  )
}

export function outcome(r: Run) {
  if (r.status !== 'done') return STATUS[r.status]
  if (r.inputs.imported) return 'Imported'
  const test = r.result.test
  if (!test) return 'Finished'
  if (test.failed || test.exit_code) return 'Test failed'
  return test.ended === 'finished' && test.exit_code === 0 && test.passed > 0 ? 'Passed' : 'Finished'
}
export const failed = (r: Run) => ['Failed', 'Test failed', 'Interrupted'].includes(outcome(r))
/** Hours saved for a number of reviewed gaps, or null without both times. */
export function effort(baseline: Minutes, gaps: number) {
  const { manual, assisted } = baseline
  return manual == null || assisted == null || !gaps ? null : ((manual - assisted) * gaps) / 60
}

export function runsCsv(runs: Run[]) {
  const lines = [
    [
      'Run',
      'Core',
      'Command',
      'Status',
      'Simulated',
      'Started UTC',
      'New core lines',
      'Input',
      'Output',
      'Partial usage',
    ],
    ...runs.map((r) => [
      r.id,
      r.inputs.core,
      r.inputs.command,
      outcome(r),
      r.simulated,
      new Date(r.created * 1000).toISOString(),
      r.result.coverage?.new,
      r.result.usage?.reported ? r.result.usage.input : '',
      r.result.usage?.reported ? r.result.usage.output : '',
      r.result.usage?.partial,
    ]),
  ]
  return lines
    .map((row) =>
      row
        .map((value) => {
          let text = String(value ?? '')
          if (/^\s*[=+@-]/.test(text)) text = "'" + text
          return '"' + text.replaceAll('"', '""') + '"'
        })
        .join(','),
    )
    .join('\r\n')
}

export function download(runs: Run[]) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([runsCsv(runs)], { type: 'text/csv;charset=utf-8' }))
  link.download = 'project-runs.csv'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

/** The stages of the work on one gap, in order. */
export const STAGES: Record<Stage, string> = {
  prepare: 'Collect evidence',
  investigate: 'Investigate the cause',
  review: 'Review the answer',
  retry: 'Correct and repeat',
}

/** The price of some tokens. Unknown without receipts or without all prices. The same as in insights/usage.py. */
export function cost(u: Receipt | undefined, { input, cached, output }: Rates) {
  if (!u?.reported || input === null || cached === null || output === null) return null
  return ((u.input - u.cached) * input + u.cached * cached + u.output * output) / 1_000_000
}
export const money = (value: number | null, currency: string) =>
  value === null
    ? '—'
    : value.toLocaleString([], {
        style: 'currency',
        currency,
        maximumFractionDigits: value && Math.abs(value) < 1 ? 4 : 2,
      })

/** Records per second between two looks at the trace. Looks that are too close together say nothing. */
export function throughput(samples: Sample[]): Point[] {
  const points: Point[] = []
  let last = samples[0]
  for (const s of samples.slice(1)) {
    const seconds = s.t - last.t
    if (seconds < 1) continue
    if (s.records >= last.records)
      points.push({
        at: s.t,
        value: (s.records - last.records) / seconds,
        label: duration(s.t) + ' after arming',
        detail: count(s.records) + ' records · ' + s.passed + ' passed · ' + s.failed + ' failed',
      })
    last = s
  }
  return points
}
