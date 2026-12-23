import { useState } from 'react'
import { Heading, Panel, Tabs } from '../../components/ui'
import type { Insights, Project, Settings } from '../../lib/api'
import { api } from '../../lib/api'
import { UsageTable, Composition } from '../runs/AgentUsage'
import { StageTime } from '../runs/Effort'
import { Capacity, Prices, StageTimes } from './Assumptions'
import { Operations } from './Operations'
import { Quality } from './Quality'
import { SoftwareChecks } from './SoftwareChecks'

type Props = { project: Project; data: Insights; refresh: () => Promise<void>; agentProblem: string }
const tabs = ['Engineering impact', 'Triage quality', 'Software checks'] as const

export function Impact({ project: p, data, refresh, agentProblem }: Props) {
  const [tab, select] = useState<(typeof tabs)[number]>('Engineering impact')
  const { baseline, rates } = p.settings
  async function save(change: Partial<Settings>) {
    await api('PUT', 'projects/' + p.id + '/settings', { ...p.settings, ...change })
    await refresh()
  }
  return (
    <>
      <Heading>Impact & quality</Heading>
      <Tabs items={tabs} value={tab} onChange={select} label="Impact" />
      {tab === 'Engineering impact' && (
        <div className="stack">
          <Operations data={data} baseline={baseline} />
          <Panel title="Manual and assisted time by stage">
            <StageTime baseline={baseline} />
          </Panel>
          <StageTimes baseline={baseline} reviewed={data.quality.reviewed} save={save} />
          <div className="split halves">
            <Prices rates={rates} save={save} />
            <Capacity baseline={baseline} />
          </div>
          <Panel title="Tokens per agent">
            <UsageTable used={data.agents} rates={rates} />
            <div className="pad">
              <Composition usage={data.usage} />
              <small>Includes sessions started by hand and retries. Simulated runs are left out.</small>
            </div>
          </Panel>
        </div>
      )}
      {tab === 'Triage quality' && <Quality data={data} />}
      {tab === 'Software checks' && <SoftwareChecks project={p} agentProblem={agentProblem} />}
    </>
  )
}
