import { Table } from '../../components/ui'
import { StackedBar } from '../../components/charts'
import type { Agent, AgentUsage as Used, Rates, Receipt } from '../../lib/api'
import { cost, count, money, tokens } from './metrics'

const AGENTS: Record<Agent, string> = {
  triage: 'Triage agent',
  summary: 'Summary agent',
  links: 'Link agent',
  tests: 'Test writer agent',
}
/** These are not a part of a run, so they are only listed once they were used. */
const APART: readonly Agent[] = ['links', 'tests']
const shown = (used: Used) =>
  (Object.keys(AGENTS) as Agent[]).filter((key) => !APART.includes(key) || used[key])
const LOCAL = ['Orchestrator', 'Coverage agent']

/** Older runs only know a total, and only the triage agent existed then. */
export const byAgent = (result: { agents?: Used; usage?: Receipt }): Used =>
  result.agents ?? (result.usage ? { triage: result.usage } : {})

/** One row per agent. Cached input is part of the input and is not counted twice. */
export function UsageTable({ used, rates }: { used: Used; rates: Rates }) {
  const value = (u: Receipt | undefined, key: 'input' | 'cached' | 'output') =>
    u?.reported ? count(u[key]) : '—'
  return (
    <Table columns={['Agent', 'Runs on', 'Sessions', 'Input', 'Of it cached', 'Output', 'Tokens', 'Cost']}>
      {LOCAL.map((name) => (
        <tr key={name}>
          <td>{name}</td>
          <td>This PC</td>
          <td>—</td>
          <td>0</td>
          <td>0</td>
          <td>0</td>
          <td>0</td>
          <td>—</td>
        </tr>
      ))}
      {shown(used).map((key) => {
        const u = used[key]
        return (
          <tr key={key}>
            <td>{AGENTS[key]}</td>
            <td>Model</td>
            <td>{u?.attempts ? u.reported + ' of ' + u.attempts + ' metered' : 'None'}</td>
            <td>{value(u, 'input')}</td>
            <td>{value(u, 'cached')}</td>
            <td>{value(u, 'output')}</td>
            <td>
              <strong>{tokens(u)}</strong>
            </td>
            <td>{money(cost(u, rates), rates.currency)}</td>
          </tr>
        )
      })}
    </Table>
  )
}

/** What the tokens were: new input, cached input and output. */
export function Composition({ usage: u }: { usage?: Receipt }) {
  if (!u?.reported) return <p>No token receipts. The model did not run, or its sessions were not metered.</p>
  return (
    <div className="stack">
      <StackedBar
        label="Composition of the tokens"
        format={count}
        segments={[
          { label: 'New input', value: u.input - u.cached, series: 1 },
          { label: 'Cached input', value: u.cached, series: 2 },
          { label: 'Output', value: u.output, series: 3 },
        ]}
      />
      <small>
        {u.reported} of {u.attempts} sessions metered{u.partial && ' · the total is at least this high'}
      </small>
    </div>
  )
}
