import { useState } from 'react'
import { Badge, Button, Heading, Input, Notice, Select, Tabs, Toggle } from '../../components/ui'
import { api, type LinkJob, type Project, type Run, type Settings } from '../../lib/api'
import { useAction } from '../../lib/async'
import { Cores, type SaveSettings } from './Cores'
import { CodeSearch } from './CodeSearch'
import { DeleteProject } from './DeleteProject'
import { LinkRules } from './LinkRules'
import { Policy } from './Policy'
import { Binaries, Images } from './Files'
import { PathField } from './ProjectList'

const tabs = ['General', 'AXF files', 'Drivers & testers', 'Recording', 'Agents'] as const
type Props = {
  project: Project
  runs: Run[]
  canPick: boolean
  refresh: () => Promise<void>
  problem: string
  links: LinkJob | null
  initial?: string
}

export function Setup({ project: p, runs, refresh, canPick, problem, links, initial }: Props) {
  const [tab, select] = useState<(typeof tabs)[number]>(tabs[Number(initial)] ?? tabs[0])
  const [saved, notify] = useState('')
  const save: SaveSettings = async (settings) => {
    await api('PUT', 'projects/' + p.id + '/settings', settings)
    await refresh()
    notify('Settings saved')
  }
  return (
    <>
      <Heading
        tag={<Badge>{p.name}</Badge>}
        actions={
          <span role="status" className="ok">
            {saved}
          </span>
        }
      >
        Project setup
      </Heading>
      <Tabs
        items={tabs}
        label="Setup"
        value={tab}
        onChange={(next) => {
          notify('')
          select(next)
        }}
      />
      <div onChange={() => notify('')} className="stack">
        {p.state === 'preparing' && <p role="status">{p.progress || 'Preparing project…'}</p>}
        <Notice>{p.problem}</Notice>
        {tab === 'General' && (
          <>
            <Source p={p} canPick={canPick} refresh={refresh} />
            <Cores project={p} save={save} canPick={canPick} />
            <CodeSearch project={p} />
            <RemoveProject project={p} runs={runs} refresh={refresh} />
          </>
        )}
        {tab === 'AXF files' && <Images project={p} refresh={refresh} />}
        {tab === 'Drivers & testers' && <Binaries project={p} refresh={refresh} />}
        {tab === 'Recording' && <Recording settings={p.settings} save={save} canPick={canPick} />}
        {tab === 'Agents' && (
          <>
            <Policy settings={p.settings} save={save} problem={problem} />
            <LinkRules project={p} job={links} problem={problem} />
          </>
        )}
      </div>
    </>
  )
}
function Source({ p, refresh, canPick }: { p: Project; refresh: Props['refresh']; canPick: boolean }) {
  const [name, setName] = useState(p.name)
  const [source, setSource] = useState(p.source_root)
  const [tester, setTester] = useState(p.tester_root)
  const { execute, error, pending } = useAction()
  const changed = name !== p.name || source !== p.source_root || tester !== p.tester_root
  return (
    <div className="stack">
      <div className="grid">
        <PathField
          label="Firmware source"
          placeholder="Enter source path"
          value={source}
          change={setSource}
          canPick={canPick}
        />
        <PathField
          label="Tester source"
          placeholder="Enter tester source path"
          value={tester}
          change={setTester}
          canPick={canPick}
        />
        <Input label="Project name" value={name} onChange={(e) => setName(e.target.value)} />
        <div className="actions align-end">
          <small>{p.sources?.functions ?? 0} indexed functions</small>
          <Button
            disabled={pending || p.state === 'preparing'}
            onClick={() => execute(() => api('POST', 'projects/' + p.id + '/prepare'))}
          >
            Rebuild index
          </Button>
          {changed && (
            <Button
              disabled={pending}
              onClick={() =>
                execute(async () => {
                  await api('PUT', 'projects/' + p.id, { name, source_root: source, tester_root: tester })
                  await refresh()
                })
              }
            >
              Save changes
            </Button>
          )}
        </div>
      </div>
      <Notice>{error}</Notice>
    </div>
  )
}
function RemoveProject({ project, runs, refresh }: Pick<Props, 'project' | 'runs' | 'refresh'>) {
  const [deleting, ask] = useState(false)
  return (
    <div>
      <Button variant="danger" onClick={() => ask(true)}>
        Delete project
      </Button>
      {deleting && <DeleteProject project={project} runs={runs} refresh={refresh} close={() => ask(false)} />}
    </div>
  )
}
function Recording({
  settings,
  save,
  canPick,
}: {
  settings: Settings
  save: SaveSettings
  canPick: boolean
}) {
  const [draft, set] = useState(settings)
  const { execute, error, pending } = useAction()
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault()
        execute(() => save(draft))
      }}
    >
      <div className="grid">
        <Select
          label="Export format"
          value={draft.export_format}
          onChange={(e) => set({ ...draft, export_format: e.target.value === 'xml' ? 'xml' : 'json' })}
        >
          <option value="xml">XML</option>
          <option value="json">XML + JSON</option>
        </Select>
        <Input
          label="Timeout in minutes (0 disables)"
          required
          type="number"
          min={0}
          value={draft.timeout_minutes}
          onChange={(e) => set({ ...draft, timeout_minutes: Number(e.target.value) })}
        />
      </div>
      <PathField
        label="Artifact folder"
        canPick={canPick}
        value={draft.artifact_folder}
        change={(artifact_folder) => set({ ...draft, artifact_folder })}
      />
      <Toggle checked={draft.keep_trace} onChange={(keep_trace) => set({ ...draft, keep_trace })}>
        Keep raw trace
      </Toggle>
      <Toggle checked={draft.check_fifo} onChange={(check_fifo) => set({ ...draft, check_fifo })}>
        Stop when the burst check finds FIFO overflows
      </Toggle>
      {!draft.check_fifo && (
        <p>
          A recording with FIFO overflows only adds lines that ran. It never proves that a line was missed.
        </p>
      )}
      <Notice>{error}</Notice>
      <div className="actions">
        <Button type="submit" variant="primary" disabled={pending}>
          Save recording settings
        </Button>
      </div>
    </form>
  )
}
