import { useState } from 'react'
import { Empty } from '../../components/ui'
import type { RunEvent } from '../../lib/api'
import { PARTS, STEPS } from '../../lib/harness'

const text = (e: RunEvent) =>
  e.text ||
  (e.kind === 'start'
    ? (STEPS[e.step]?.says.replace('{core}', 'the selected core') ?? 'Started')
    : 'Completed')

/** compact: only the latest events, without the search. */
export function EventLog({ events, compact = false }: { events: RunEvent[]; compact?: boolean }) {
  const [filter, search] = useState('')
  const shown = compact
    ? events.slice(-8)
    : events.filter((e) =>
        (e.node + ' ' + e.step + ' ' + e.text).toLowerCase().includes(filter.toLowerCase()),
      )
  return (
    <>
      {!compact && (
        <div className="pad">
          <input
            aria-label="Search events"
            value={filter}
            placeholder="Enter event text"
            onChange={(e) => search(e.target.value)}
          />
        </div>
      )}
      <div className="event-log">
        {!events.length && <Empty>No events yet</Empty>}
        {events.length > 0 && !shown.length && <Empty>No matching events</Empty>}
        {shown.map((e) => (
          <div key={e.id} data-kind={e.kind}>
            <time>{new Date(e.ts * 1000).toLocaleTimeString([], { hour12: false })}</time>
            <span>{PARTS[e.node]?.title ?? e.step}</span>
            <span>{text(e)}</span>
          </div>
        ))}
      </div>
    </>
  )
}
