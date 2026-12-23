import type { PowerView } from '../../lib/api'
import { duration } from '../../lib/run'

export const POWERVIEW: Record<PowerView['state'], { title: string; tone: string; help?: string }> = {
  ready: { title: 'Answers', tone: 'ok' },
  script: { title: 'Runs the script', tone: 'running' },
  waiting: { title: 'Waits for you', tone: 'warn', help: 'Answer the dialog in TRACE32, or stop the run.' },
  busy: { title: 'Busy', tone: 'running' },
  stuck: {
    title: 'Does not answer',
    tone: 'bad',
    help: 'It also does no work. The run ends by itself if this goes on.',
  },
  dialog: {
    title: 'Blocked by a message',
    tone: 'bad',
    help: 'Close the message in TRACE32. Otherwise the run ends by itself.',
  },
}

/** Shows what TRACE32 does while a step takes longer. Nothing while it answers at once. */
export function PowerViewState({ view, now }: { view?: PowerView | null; now: number }) {
  if (!view || view.state === 'ready') return null
  const { title, tone, help } = POWERVIEW[view.state]
  return (
    <section className={'powerview ' + tone}>
      <div className="between">
        {/* Only the state is announced, not every second of it. */}
        <strong role="status">TRACE32 · {title}</strong>
        <small className="powerview-line">
          <code>{view.doing}</code>
          {view.since && <span>for {duration(now - view.since)}</span>}
        </small>
      </div>
      {view.text && <p>{view.text}</p>}
      {view.output && (
        <p className="powerview-line">
          <small>Last output of the script</small>
          <code>{view.output}</code>
        </p>
      )}
      {help && <small>{help}</small>}
    </section>
  )
}
