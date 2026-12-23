import { useState } from 'react'
import { Badge, Button, Metric, Notice, Panel, Table } from '../../components/ui'
import {
  api,
  type LinkExample,
  type LinkJob,
  type LinkRule,
  type LinksView,
  type Project,
  type RuleState,
} from '../../lib/api'
import { useAction, useRead } from '../../lib/async'
import { noun, tokens } from '../runs/metrics'

const STATES: Record<RuleState, string> = {
  proposed: 'To confirm',
  confirmed: 'Confirmed',
  rejected: 'Rejected',
}
const TONES: Record<RuleState, string> = { proposed: 'warn', confirmed: 'ok', rejected: '' }
const order: RuleState[] = ['proposed', 'confirmed', 'rejected']

/** What a rule says, in words. The server counts arguments from 0. */
export function sentence({ rule: r }: LinkRule) {
  const nth = `argument ${r.argument + 1}`
  if (r.kind === 'register')
    return `${r.function} stores the function in ${nth}. It is called later through ${r.pointer}.`
  if (r.kind === 'wrapper') return `${r.function} calls the function in ${nth}.`
  const value = r.sender
    ? `The value in ${nth} of ${r.sender}`
    : r.field
      ? `The value written to ${r.field}`
      : 'A value from outside the firmware'
  return r.table
    ? `${value} selects a row of ${r.table}.`
    : `${value} selects a case of the switch in ${r.receiver}.`
}

/** Rules for calls that the AXF does not show. The link agent proposes them, a person decides. */
export function LinkRules({
  project,
  job: last,
  problem,
}: {
  project: Project
  job: LinkJob | null
  problem: string
}) {
  const [decided, count] = useState(0)
  const { execute, error, pending } = useAction()
  const job = last?.project_id === project.id ? last : null
  const running = job?.state === 'running'
  const path = 'projects/' + project.id + '/code/'
  const { data, error: unread } = useRead<LinksView>(
    path + 'links',
    [job?.id, job?.state, project.state, decided].join(),
  )
  const decide = (id: number, accept: boolean) =>
    execute(async () => {
      await api('POST', path + 'rules/' + id, { accept })
      count((n) => n + 1)
    })
  const rules = order.flatMap((state) => (data?.rules ?? []).filter((r) => r.state === state))
  const open = rules.filter((r) => r.state === 'proposed').length
  return (
    <Panel
      title="Indirect calls"
      action={
        running ? (
          <Button disabled={pending} onClick={() => execute(() => api('POST', path + 'links/stop'))}>
            Stop
          </Button>
        ) : (
          <Button
            disabled={pending || Boolean(problem) || project.state !== 'ready'}
            onClick={() => execute(() => api('POST', path + 'links'))}
          >
            Find rules
          </Button>
        )
      }
    >
      <div className="pad stack">
        <p>
          Tables, messages, timers and overlay loaders call functions without naming them. The link agent
          describes how this firmware does it. The triage agent only uses rules that you confirm.
        </p>
        <div className="metrics three">
          <Metric
            label="Calls through pointers"
            value={data?.figures?.pointer_calls.toLocaleString() ?? '—'}
            detail="In the firmware source"
          />
          <Metric
            label="Target found by code"
            value={data?.figures?.with_target.toLocaleString() ?? '—'}
            detail="Possible targets, without a rule"
          />
          <Metric
            label="Confirmed rules"
            value={data ? rules.filter((r) => r.state === 'confirmed').length : '—'}
            detail={open ? open + ' to confirm' : 'None to confirm'}
          />
        </div>
        <Notice>{problem || error || unread}</Notice>
        {job && (
          <p role="status">
            {running ? job.doing || 'Starting the link agent…' : job.message}
            {job.usage.reported > 0 && <small> · {tokens(job.usage)} tokens</small>}
          </p>
        )}
        {data && !rules.length && !running && <p>No rules yet.</p>}
        {rules.map((r) => (
          <Rule key={r.id} rule={r} pending={pending} decide={(accept) => decide(r.id, accept)} />
        ))}
      </div>
    </Panel>
  )
}

function Rule({
  rule: r,
  pending,
  decide,
}: {
  rule: LinkRule
  pending: boolean
  decide: (accept: boolean) => void
}) {
  const { links, functions, explains, evidence, examples } = r.detail
  return (
    <section aria-label={r.rule.title} className="stack rule">
      <div className="between">
        <span className="row">
          <strong>{r.rule.title}</strong>
          <Badge tone={TONES[r.state]}>{STATES[r.state]}</Badge>
        </span>
        <span className="row">
          {r.state !== 'confirmed' && (
            <Button disabled={pending} aria-label={'Confirm ' + r.rule.title} onClick={() => decide(true)}>
              Confirm
            </Button>
          )}
          {r.state !== 'rejected' && (
            <Button disabled={pending} aria-label={'Reject ' + r.rule.title} onClick={() => decide(false)}>
              Reject
            </Button>
          )}
        </span>
      </div>
      <p>{sentence(r)}</p>
      <p>
        {r.reason} <code>{evidence}</code>
      </p>
      {explains.length > 0 && <p>Explains why these ran: {explains.join(', ')}</p>}
      <details>
        <summary>
          {noun(links, 'link')} to {noun(functions, 'function')}
        </summary>
        <Examples rows={examples} />
        {links > examples.length && <small>Examples only.</small>}
      </details>
    </section>
  )
}

function Examples({ rows }: { rows: LinkExample[] }) {
  return (
    <Table columns={['From', 'To', 'Through', 'Place']}>
      {rows.map((e, i) => (
        <tr key={i}>
          <td>{e.function || 'Outside'}</td>
          <td>{e.target}</td>
          <td>{e.via}</td>
          <td>
            <code>{e.file + ':' + e.line}</code>
          </td>
        </tr>
      ))}
    </Table>
  )
}
