import { Badge, Button, Notice, Panel, Table } from '../../components/ui'
import { api, type TestJob, type TestProposal } from '../../lib/api'
import { useAction } from '../../lib/async'
import type { Navigate } from '../../app/navigation'
import { tokens } from '../runs/metrics'
import { status } from './proposals'

type Props = {
  job: TestJob
  proposals: TestProposal[]
  path: string
  go: Navigate
  open: (id: number) => void
}

/** The agent at work. A loop also shows its tries, each with its recording. */
export function Progress({ job, proposals, path, go, open }: Props) {
  const { pending, error, execute } = useAction()
  const running = job.state === 'running'
  const { loop } = job
  const tries = loop ? proposals.filter((p) => p.detail.loop === job.id).reverse() : []
  const ended = loop?.filled
    ? { text: 'Gap closed', tone: 'ok' }
    : loop && job.state === 'done'
      ? { text: 'Gap still open', tone: 'warn' }
      : { text: job.state, tone: job.state === 'failed' ? 'bad' : '' }
  return (
    <Panel
      title={loop ? 'Test loop · try ' + loop.try + ' of ' + loop.tries : 'Test writer agent'}
      action={
        running ? (
          <Button
            variant="danger"
            disabled={pending}
            onClick={() => execute(() => api('POST', path + '/stop'))}
          >
            Stop
          </Button>
        ) : (
          <Badge tone={ended.tone}>{ended.text}</Badge>
        )
      }
    >
      <div className="pad stack">
        <p role="status">
          {running ? job.doing || 'Starting the agent…' : job.message}
          {job.usage.reported > 0 && <small> · {tokens(job.usage)} tokens</small>}
        </p>
        {tries.length > 0 && (
          <Table columns={['Try', 'Command', 'Recording', 'Result', 'Lines reached']}>
            {tries.map((p, i) => {
              const [recording] = p.recordings
              return (
                <tr key={p.id}>
                  <td>{i + 1}</td>
                  <td className="about">
                    <button className="link mono" onClick={() => open(p.id)}>
                      {p.command || 'Proposal #' + p.id}
                    </button>
                  </td>
                  <td>
                    {recording ? (
                      <button className="link" onClick={() => go(recording.id)}>
                        Run #{recording.id}
                      </button>
                    ) : (
                      'None'
                    )}
                  </td>
                  <td>
                    <Badge tone={status(p).tone}>{status(p).text}</Badge>
                  </td>
                  <td>
                    {recording && recording.outcome !== 'recording'
                      ? recording.reached.length + ' of ' + p.target.lines.length
                      : '–'}
                  </td>
                </tr>
              )
            })}
          </Table>
        )}
        <Notice>{error}</Notice>
      </div>
    </Panel>
  )
}
