import type { Job, Run, RunEvent, Step } from './api'

type Status = 'idle' | 'active' | 'done' | 'failed' | 'stopped'

/** Adds events and drops repeats. The live stream and a reload can deliver the same ones. */
export function merge(old: RunEvent[], added: RunEvent[]): RunEvent[] {
  const last = old.at(-1)?.id ?? 0
  if (added.every((e) => e.id > last)) return added.length ? [...old, ...added] : old
  const byId = new Map([...old, ...added].map((e) => [e.id, e]))
  return [...byId.values()].sort((a, b) => a.id - b.id)
}

/** What the triage agent does right now, in one line. */
export function doingNow(job: Job): string {
  const busy = job.gaps.filter((g) => g.state === 'running')
  return busy.length > 1 ? busy.length + ' gaps at the same time' : busy[0]?.doing || 'Starting'
}

export interface Phase {
  name: string
  steps: (Step & { status: Status; seconds: number | null })[]
  status: Status
  events: RunEvent[]
}

/** The phases of a run with the state of every step, worked out from its events.
 * triage: whether the triage agent still explains gaps of this run, although it has ended. */
export function phases(steps: Step[], run: Run | null, events: RunEvent[], triage = false): Phase[] {
  const status: Record<string, Status> = {}
  const times: Record<string, { start: number; end?: number }> = {}
  for (const e of events) {
    if (e.kind === 'log') continue
    status[e.step] = e.kind === 'start' ? 'active' : e.kind
    if (e.kind === 'start') times[e.step] = { start: e.ts }
    else if (times[e.step]) times[e.step].end = e.ts
  }
  if (run && run.status !== 'running') {
    const ended: Status = run.status === 'failed' ? 'failed' : 'stopped'
    for (const id in status)
      if ((status[id] === 'active' && !(triage && id === 'triage')) || status[id] === 'failed')
        status[id] = ended
  }
  const over = !!run && run.status !== 'running'
  const found: Phase[] = []
  for (const s of steps) {
    if (found.at(-1)?.name !== s.phase) found.push({ name: s.phase, steps: [], status: 'idle', events: [] })
    const time = times[s.id]
    found
      .at(-1)!
      .steps.push({ ...s, status: status[s.id] ?? 'idle', seconds: time?.end ? time.end - time.start : null })
  }
  for (const p of found) {
    const all = p.steps.map((s) => s.status)
    p.status =
      all.find((x) => x === 'failed' || x === 'stopped') ??
      (all.every((x) => x === 'done' || (over && x === 'idle' && all.includes('done')))
        ? 'done'
        : all.every((x) => x === 'idle')
          ? 'idle'
          : 'active')
    const ids = new Set(p.steps.map((s) => s.id))
    p.events = events.filter((e) => ids.has(e.step))
  }
  return found
}

/** The phase to look at: the one at work, the one that ended the run, or the last one reached. */
export const livePhase = (all: Phase[]) =>
  all.find((p) => !['idle', 'done'].includes(p.status)) ?? all.findLast((p) => p.status === 'done') ?? all[0]

export function duration(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  const [h, m] = [Math.floor(s / 3600), Math.floor(s / 60) % 60]
  if (h) return `${h} h ${m} min`
  return m ? `${m} min ${s % 60} s` : `${s} s`
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`
  return `${(n / 1024 ** 3).toFixed(1)} GB`
}

/** Size of the files that runs saved in their folders. */
export const savedBytes = (runs: Run[]) =>
  runs.flatMap((r) => (r.result.folder && r.result.files) || []).reduce((sum, f) => sum + f.size, 0)

/** The command without the program name, which is the same in every run. */
export const shortCommand = (command: string) => command.trim().replace(/^\S+\s+(?=\S)/, '')

/** What a short list calls a run. An import has a name instead of a command. */
export const runName = ({ inputs }: Run) => (inputs.imported ? inputs.command : shortCommand(inputs.command))

export const fileName = (path: string) => path.split(/[\\/]/).filter(Boolean).at(-1) ?? ''

/** A percentage that says 100% or 0% only when that is exactly true. */
export function share(part: number, whole: number): string {
  if (!whole) return '—'
  if (part === whole || !part) return part ? '100%' : '0%'
  return `${Math.min(99.9, Math.max(0.1, Math.round((part / whole) * 1000) / 10)).toFixed(1)}%`
}

/** When something started. The date is left out for today. */
export function started(ts: number): string {
  const d = new Date(ts * 1000)
  const time = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })
  return d.toDateString() === new Date().toDateString()
    ? time
    : `${d.toLocaleDateString([], { day: 'numeric', month: 'short' })} ${time}`
}
