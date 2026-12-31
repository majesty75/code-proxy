import { useState } from 'react'
import { Button, Dialog, Notice, Select } from '../../components/ui'
import { api, type Project, type TestProposal } from '../../lib/api'
import { useAction } from '../../lib/async'
import { coresOf, lines } from './proposals'

export type LoopTarget = { gap: string; function: string; module: string; lines: number[] }
type Props = {
  project: Project
  gap: LoopTarget & Pick<TestProposal, 'view'>
  close: () => void
  /** Called after the server accepted the loop. */
  started: () => void
}

/** What a person approves by starting a loop: recordings on the board that nobody looks at first. */
export function LoopDialog({ project, gap, close, started }: Props) {
  const { settings, inputs, files } = project
  const cores = coresOf(settings, gap.view)
  const [core, pick] = useState(cores.includes(inputs.core) ? inputs.core : (cores[0] ?? ''))
  const { pending, error, execute } = useAction()
  const name = (id: number | null) => files.find((f) => f.id === id)?.name ?? 'Not chosen'
  const minutes = settings.timeout_minutes
  const facts = [
    ['ADB device', inputs.device || 'Not chosen'],
    ['Driver', name(inputs.driver)],
    ['Tester', name(inputs.tester)],
    ['Tries', 'At most ' + settings.tests.tries + ', with earlier ones'],
    ['Longest recording', minutes ? minutes + ' min' : 'No limit'],
  ]
  const start = () =>
    execute(async () => {
      await api('POST', 'projects/' + project.id + '/tests/loop', { view: gap.view, gap: gap.gap, core })
      close()
      started()
    })
  return (
    <Dialog title="Start test loop" close={close}>
      <div className="stack">
        <p>
          {lines(gap.lines)} of <code>{gap.function || gap.module}</code>
        </p>
        <p>
          The agent proposes a command for a test that exists. The harness records it, merges the coverage and
          checks the lines. It repeats this until all of them ran.
        </p>
        {cores.length > 1 && (
          <Select label="Core" value={core} onChange={(e) => pick(e.target.value)}>
            {cores.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </Select>
        )}
        <dl className="facts">
          {facts.map(([title, value]) => (
            <div key={title}>
              <dt>{title}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <p className="warn">
          The commands run on the board without a review. The loop stops before a test whose code suggests a
          change of the device for good, or that needs a preparation.
        </p>
        <Notice>{error}</Notice>
        <div className="actions">
          <Button onClick={close}>Cancel</Button>
          <Button variant="primary" disabled={pending} onClick={start}>
            {pending ? 'Starting…' : 'Start loop'}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
