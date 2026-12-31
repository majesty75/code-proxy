import { useState } from 'react'
import { Check, Play } from 'lucide-react'
import { Badge, Button, Input, Notice, Panel, Table } from '../../components/ui'
import { api, type TestProposal } from '../../lib/api'
import { useAction } from '../../lib/async'
import { CAUSES } from '../../lib/causes'
import { viewFilter, type Navigate } from '../../app/navigation'
import { Swatch } from '../coverage/Categories'
import { KINDS, lines, nextStep, over, RESULTS, status } from './proposals'

type Props = { proposal: TestProposal; path: string; go: Navigate }

export function Proposal({ proposal: p, path, go }: Props) {
  const [command, edit] = useState(p.command)
  const { pending, error, execute } = useAction()
  const { target, detail } = p
  const state = status(p)
  const decide = (next: TestProposal['state']) =>
    execute(() => api('POST', path + '/' + p.id, { state: next, command }))
  // After a part was reached, the rest is another gap, which needs its own reason first.
  const again = over(p) && p.result !== 'partly'
  const facts = [
    ['Module', target.module],
    ['Lines', lines(target.lines) + ' of ' + target.file.split(/[\\/]/).at(-1)],
    ['View', p.view],
  ]
  return (
    <Panel
      title={target.function || target.module}
      action={
        <Button variant="link" onClick={() => go('review', viewFilter(p.view, { ...target, gap: p.gap }))}>
          Open gap
        </Button>
      }
    >
      <div className="pad stack">
        <div className="between">
          <Badge tone={state.tone}>{state.text}</Badge>
          <small>
            #{p.id} · {KINDS[p.kind]}
            {p.decided_by === 'loop' && ' · Approved by the loop'}
          </small>
        </div>
        {p.kind === 'command' && p.state !== 'rejected' && <Steps proposal={p} />}
        {nextStep(p) && <p>{nextStep(p)}</p>}
        <dl className="facts">
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
          <div>
            <dt>Reason</dt>
            <dd>
              <Swatch mark={detail.reason.category} /> {CAUSES[detail.reason.category].title}
              {detail.reason.summary && ' · ' + detail.reason.summary}
            </dd>
          </div>
        </dl>
        {p.kind === 'command' && (
          <Input
            className="mono"
            label="Test command"
            readOnly={p.state !== 'proposed'}
            value={command}
            onChange={(e) => edit(e.target.value)}
          />
        )}
        <div className="stack">
          <h3>{p.kind === 'command' ? 'Why this should reach the lines' : 'Why no test can do it today'}</h3>
          <p>{detail.why}</p>
        </div>
        {detail.needs && (
          <div className="stack">
            <h3>{p.kind === 'command' ? 'Before the test' : 'What is missing'}</h3>
            <p>{detail.needs}</p>
          </div>
        )}
        {detail.warnings.map((text) => (
          <p className="warn" key={text}>
            {text}.
          </p>
        ))}
        <details open={p.state === 'proposed'}>
          <summary>Evidence · {detail.evidence.length}</summary>
          {detail.evidence.map((e, i) => (
            <p key={i}>
              {e.claim}　
              <code>
                {e.type === 'test' && 'Tester · '}
                {e.type === 'run' && 'Recording '}
                {e.ref}
              </code>
            </p>
          ))}
        </details>
        {p.recordings.length > 0 && (
          <Table columns={['Run', 'Result', 'Lines reached']}>
            {p.recordings.map((r) => (
              <tr key={r.id}>
                <td>
                  <button className="link" onClick={() => go(r.id)}>
                    Run #{r.id}
                  </button>
                </td>
                <td>
                  <Badge tone={RESULTS[r.outcome].tone}>
                    {r.outcome === 'reached' ? 'Reached' : RESULTS[r.outcome].text}
                  </Badge>{' '}
                  {r.test_failed && <span className="bad">Test failed</span>}
                </td>
                <td>
                  {r.reached.length} of {target.lines.length}
                </td>
              </tr>
            ))}
          </Table>
        )}
        <Notice>{error}</Notice>
        <div className="actions">
          {p.state !== 'rejected' && p.result !== 'recording' && p.result !== 'confirmed' && (
            <Button variant="danger" disabled={pending} onClick={() => decide('rejected')}>
              Reject
            </Button>
          )}
          {p.state === 'approved' && !p.recordings.length && (
            <Button disabled={pending} onClick={() => decide('proposed')}>
              Edit again
            </Button>
          )}
          {again && (
            <Button
              variant={p.state === 'rejected' ? 'primary' : 'plain'}
              disabled={pending}
              onClick={() => execute(() => api('POST', path, { view: p.view, gap: p.gap }))}
            >
              Propose another test
            </Button>
          )}
          {p.state === 'proposed' && p.kind === 'command' && (
            <Button
              variant="primary"
              disabled={pending || !command.trim()}
              onClick={() => decide('approved')}
            >
              <Check />
              Approve
            </Button>
          )}
          {p.state === 'approved' && p.result !== 'recording' && (
            <Button variant="primary" onClick={() => go('new', 't' + p.id)}>
              <Play />
              {p.recordings.length ? 'Record again' : 'Fill in test run'}
            </Button>
          )}
        </div>
      </div>
    </Panel>
  )
}

function Steps({ proposal: p }: { proposal: TestProposal }) {
  const proven = p.result === 'reached' || p.result === 'confirmed'
  const steps = [
    { name: 'Proposed', done: true },
    { name: 'Approved', done: p.state === 'approved' },
    {
      name: 'Recorded',
      done: p.recordings.some((r) => !['recording', 'simulated', 'failed'].includes(r.outcome)),
    },
    { name: 'Reached', done: proven },
    { name: 'Confirmed', done: p.result === 'confirmed' },
  ]
  return (
    <ol className="pipeline flat" aria-label="Progress">
      {steps.map(({ name, done }, i) => (
        <li key={name} className={done ? 'done' : 'idle'}>
          <b>{done ? <Check /> : i + 1}</b>
          {name}
        </li>
      ))}
    </ol>
  )
}
