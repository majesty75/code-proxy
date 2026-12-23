import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type State, type Job, type Run, type RunEvent, type Sample } from '../lib/api'
import { merge } from '../lib/run'
import { message } from '../lib/async'

type Update =
  | { type: 'event'; event: RunEvent }
  | { type: 'run'; run: Run }
  | { type: 'explain'; job: Job }
  | { type: 'projects' | 'coverage' }

/** What the page of one run shows beyond the list of runs. */
type Detail = { id?: number; events: RunEvent[]; samples: Sample[] }

export function useHarness(runId?: number) {
  const [state, setState] = useState<State>()
  const [online, setOnline] = useState(false)
  const [error, setError] = useState('')
  const [version, bump] = useState(0)
  const [detail, setDetail] = useState<Detail>({ events: [], samples: [] })
  const current = useRef(runId)
  const revision = useRef(0)
  const fail = useCallback((e: unknown) => setError(message(e)), [])
  const change = useCallback((id: number, update: (old: Detail) => Partial<Detail>) => {
    setDetail((old) => {
      const own = old.id === id ? old : { id, events: [], samples: [] }
      return { ...own, ...update(own) }
    })
  }, [])
  const loadEvents = useCallback(
    async (id: number) => {
      const body = await api<{ run: Run; events: RunEvent[] }>('GET', 'runs/' + id)
      if (current.current !== id) return
      change(id, (old) => ({
        events: merge(old.events, body.events),
        // The live stream can be ahead of this answer.
        samples: old.samples.length ? old.samples : (body.run.result.samples ?? []),
      }))
    },
    [change],
  )
  useEffect(() => {
    current.current = runId
    if (runId) loadEvents(runId).catch(fail)
  }, [runId, loadEvents, fail])
  const refresh = useCallback(async () => {
    const request = ++revision.current
    const next = await api<State>('GET', 'state')
    if (request !== revision.current) return
    setState(next)
    bump((v) => v + 1)
    setError('')
  }, [])
  useEffect(() => {
    const stream = new EventSource('/api/events')
    let timer: number | undefined
    function schedule() {
      if (timer !== undefined) return
      timer = window.setTimeout(() => {
        timer = undefined
        refresh().catch(fail)
      }, 150)
    }
    stream.onopen = () => {
      setOnline(true)
      refresh().catch(fail)
      if (current.current) loadEvents(current.current).catch(fail)
    }
    stream.onerror = () => setOnline(false)
    stream.onmessage = ({ data }) => {
      const update: Update = JSON.parse(data)
      if (update.type === 'event') {
        if (update.event.run_id === current.current)
          change(update.event.run_id, (old) => ({ events: merge(old.events, [update.event]) }))
        return
      }
      if (update.type === 'coverage') {
        bump((v) => v + 1)
        return
      }
      if (update.type === 'projects') {
        schedule()
        return
      }
      if (update.type === 'explain') {
        setState((old) => old && { ...old, explain: update.job })
        if (update.job.state !== 'running') bump((v) => v + 1)
        return
      }
      if (update.type === 'run') {
        const { run } = update
        const { samples } = run.result
        if (run.id === current.current && samples) change(run.id, () => ({ samples }))
        setState(
          (old) =>
            old && {
              ...old,
              active: run.status === 'running' ? run.id : old.active === run.id ? null : old.active,
              runs: [run, ...old.runs.filter((r) => r.id !== run.id)].sort((a, b) => b.id - a.id),
            },
        )
        if (run.status !== 'running') schedule()
      }
    }
    return () => {
      stream.close()
      clearTimeout(timer)
      // A counter, not an element: answers that are still on their way must be ignored.
      // oxlint-disable-next-line react-hooks/exhaustive-deps
      revision.current++
    }
  }, [refresh, fail, loadEvents, change])
  const shown = detail.id === runId ? detail : { events: [], samples: [] }
  return { state, online, error, refresh, version, events: shown.events, samples: shown.samples }
}
