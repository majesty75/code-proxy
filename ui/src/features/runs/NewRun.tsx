import { useEffect, useState } from 'react'
import { Play, Settings2 } from 'lucide-react'
import { Badge, Button, Empty, Heading, Input, Notice, Panel, Select } from '../../components/ui'
import {
  api,
  type Project,
  type Devices,
  type Inputs,
  type Problem,
  type Run,
  type TestProposal,
} from '../../lib/api'
import { message, useAction } from '../../lib/async'
import { navigate, type Navigate } from '../../app/navigation'
import { coresOf, lines } from '../tests/proposals'

type Props = {
  project: Project
  demo: boolean
  active?: Run
  go: Navigate
  previous?: Run
  /** An approved test proposal. The run is recorded for it. */
  proposal?: TestProposal
  refresh: () => Promise<void>
}
function initial(p: Project, previous?: Run, proposal?: TestProposal): Inputs {
  const input: Inputs = previous
    ? { ...p.inputs, ...previous.inputs.picked, command: previous.inputs.command, core: previous.inputs.core }
    : { ...p.inputs }
  if (proposal) {
    const cores = coresOf(p.settings, proposal.view)
    if (!cores.includes(input.core)) input.core = cores[0] ?? ''
    input.command = proposal.command
    input.proposal = proposal.id
  }
  const choice = (kind: 'driver' | 'tester') => {
    const files = p.files.filter((f) => f.kind === kind)
    return files.some((f) => f.id === input[kind])
      ? input[kind]
      : !input[kind] && files.length === 1
        ? files[0].id
        : null
  }
  return {
    ...input,
    core: Object.hasOwn(p.settings.cores, input.core) ? input.core : '',
    driver: choice('driver'),
    tester: choice('tester'),
  }
}
export function NewRun({ project: p, demo, active, go, previous, proposal, refresh }: Props) {
  const [input, set] = useState(() => initial(p, previous, proposal))
  const [devices, list] = useState<Devices>()
  const [result, show] = useState<{ input: Inputs; problems: Problem[] }>()
  const [saved, markSaved] = useState<Inputs>()
  const { pending, error, execute } = useAction()
  // The answer to an earlier choice says nothing about this one.
  const checks = result?.input === input ? result.problems : undefined
  const cores = proposal ? coresOf(p.settings, proposal.view) : Object.keys(p.settings.cores)
  const path = 'projects/' + p.id
  const image = p.settings.images[input.core]
  useEffect(() => {
    if (demo) return
    let closed = false,
      timer = 0
    async function poll() {
      try {
        const data = await api<Devices>('GET', 'devices')
        if (closed) return
        list((old) => (JSON.stringify(old) === JSON.stringify(data) ? old : data))
        if (data.devices.length === 1 && !data.devices[0].problem)
          set((old) => (old.device ? old : { ...old, device: data.devices[0].serial }))
      } catch (e) {
        if (!closed) list({ devices: [], problem: message(e) })
      }
      if (!closed) timer = window.setTimeout(poll, 4000)
    }
    poll()
    return () => {
      closed = true
      clearTimeout(timer)
    }
  }, [demo])
  useEffect(() => {
    if (demo || !input.core) return
    let stale = false
    const timer = setTimeout(
      () =>
        api<Problem[]>('POST', path + '/check', input).then(
          (v) => {
            if (!stale) show({ input, problems: v })
          },
          (e) => {
            if (!stale) show({ input, problems: [{ field: 'device', text: message(e) }] })
          },
        ),
      200,
    )
    return () => {
      stale = true
      clearTimeout(timer)
    }
  }, [input, path, devices, demo, p])
  const start = () =>
    execute(async () => {
      const { id } = await api<{ id: number }>('POST', path + '/runs', input)
      go(id)
    })
  return (
    <>
      <Heading
        tag={demo ? <Badge tone="warn">Demo run</Badge> : null}
        actions={
          <Button onClick={() => go('setup')}>
            <Settings2 />
            Project setup
          </Button>
        }
      >
        New test run
      </Heading>
      {!cores.length ? (
        <Empty>
          Configure a project core first.
          <Button variant="primary" onClick={() => go('setup')}>
            Project setup
          </Button>
        </Empty>
      ) : (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault()
            start()
          }}
        >
          {active?.project_id && (
            <p>
              Another run is active.{' '}
              <Button
                variant="link"
                onClick={() => navigate({ project: active.project_id!, page: active.id })}
              >
                Open #{active.id}
              </Button>
            </p>
          )}
          <div className="split">
            <Panel title="Test configuration">
              <div className="stack pad">
                <div className="grid">
                  <Select
                    label="Core"
                    required
                    value={input.core}
                    onChange={(e) => set({ ...input, core: e.target.value })}
                  >
                    <option value="">Select core</option>
                    {cores.map((c) => (
                      <option key={c} value={c}>
                        {c}　{p.settings.descriptions[c]}
                      </option>
                    ))}
                  </Select>
                  <Select
                    label="ADB device"
                    disabled={demo}
                    value={input.device}
                    onChange={(e) => set({ ...input, device: e.target.value })}
                  >
                    <option value="">{demo ? 'Simulated device' : 'Select device'}</option>
                    {devices?.devices.map((d) => (
                      <option key={d.serial} value={d.serial} disabled={!!d.problem}>
                        {d.serial} {d.model} {d.problem}
                      </option>
                    ))}
                  </Select>
                  {(['driver', 'tester'] as const).map((kind) => (
                    <Select
                      key={kind}
                      label={kind === 'driver' ? 'Driver' : 'Tester'}
                      value={input[kind] ?? ''}
                      onChange={(e) => set({ ...input, [kind]: Number(e.target.value) || null })}
                    >
                      <option value="">Select {kind}</option>
                      {p.files
                        .filter((f) => f.kind === kind)
                        .map((f) => (
                          <option key={f.id} value={f.id}>
                            {f.label}
                          </option>
                        ))}
                    </Select>
                  ))}
                </div>
                {proposal && (
                  <p>
                    Test proposal{' '}
                    <Button variant="link" onClick={() => go('tests', String(proposal.id))}>
                      #{proposal.id}
                    </Button>{' '}
                    for {lines(proposal.target.lines).toLowerCase()} of{' '}
                    <code>{proposal.target.function}</code>. The recording shows whether they run.
                  </p>
                )}
                <Input
                  className="mono"
                  label="Test command"
                  required
                  readOnly={!!proposal}
                  value={input.command}
                  onChange={(e) => set({ ...input, command: e.target.value })}
                />
              </div>
            </Panel>
            <Panel
              title="Preflight"
              action={
                <Badge tone={demo ? 'warn' : checks?.length === 0 ? 'ok' : 'warn'}>
                  {demo ? 'Simulated' : checks?.length === 0 ? 'Ready' : 'Check setup'}
                </Badge>
              }
            >
              <div className="stack pad">
                {demo ? (
                  <p>No hardware will be accessed.</p>
                ) : !input.core ? (
                  <p>Select a project core.</p>
                ) : !checks ? (
                  <p>Checking inputs…</p>
                ) : checks.length ? (
                  checks.map((v, i) => (
                    <p className="warn" key={i}>
                      {v.text}
                    </p>
                  ))
                ) : (
                  <p>Device and recording inputs are available.</p>
                )}
                <span>
                  AXF　<code>{p.axfs[image]?.name ?? '—'}</code>
                </span>
                <span>
                  Script　<code>{p.settings.cores[input.core]?.cmm || '—'}</code>
                </span>
                <span>Triage　{p.settings.triage.automatic ? 'Automatic' : 'On demand'}</span>
                <span>Summary　{p.settings.summary.enabled ? 'Summary agent' : 'Calculated only'}</span>
              </div>
            </Panel>
          </div>
          <Notice>{error}</Notice>
          <div className="actions">
            {saved === input && <small role="status">Inputs saved</small>}
            <Button
              disabled={pending || !input.core || saved === input}
              onClick={() =>
                execute(async () => {
                  await api('PUT', path + '/inputs', input)
                  markSaved(input)
                  await refresh()
                })
              }
            >
              Save inputs
            </Button>
            <Button
              type="submit"
              variant="primary"
              disabled={
                pending || !!active || !input.command.trim() || !input.core || (!demo && checks?.length !== 0)
              }
            >
              <Play />
              {demo ? 'Start simulation' : 'Start test run'}
            </Button>
          </div>
        </form>
      )}
    </>
  )
}
