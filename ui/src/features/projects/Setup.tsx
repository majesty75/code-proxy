import { useState } from 'react'
import { Badge, Button, Heading, Input, Notice, Panel, Select, Tabs, Toggle } from '../../components/ui'
import { navigate } from '../../app/navigation'
import { api, type Project, type Settings, type Hit } from '../../lib/api'
import { useAction } from '../../lib/async'
import { Cores, type SaveSettings } from './Cores'
import { Policy } from './Policy'
import { Binaries, Images } from './Files'
import { PathField } from './ProjectList'

const tabs = ['General', 'AXF files', 'Drivers & testers', 'Recording', 'Agents'] as const
type Props = {
  project: Project
  canPick: boolean
  refresh: () => Promise<void>
  problem: string
  initial?: string
}

export function Setup({ project: p, refresh, canPick, problem, initial }: Props) {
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
            <Search project={p} />
            <RemoveProject project={p} refresh={refresh} />
          </>
        )}
        {tab === 'AXF files' && <Images project={p} refresh={refresh} />}
        {tab === 'Drivers & testers' && <Binaries project={p} refresh={refresh} />}
        {tab === 'Recording' && <Recording settings={p.settings} save={save} canPick={canPick} />}
        {tab === 'Agents' && <Policy settings={p.settings} save={save} problem={problem} />}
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
function Search({ project }: { project: Project }) {
  const [q, set] = useState('')
  const [code, choose] = useState('firmware')
  const [hits, show] = useState<Hit[]>()
  const { execute, error, pending } = useAction()
  return (
    <details>
      <summary>Source search</summary>
      <form
        className="stack pad"
        onSubmit={(e) => {
          e.preventDefault()
          execute(async () =>
            show(
              await api<Hit[]>(
                'GET',
                'projects/' + project.id + '/search?' + new URLSearchParams({ q, code }),
              ),
            ),
          )
        }}
      >
        <div className="row">
          <select aria-label="Source index" value={code} onChange={(e) => choose(e.target.value)}>
            <option value="firmware">Firmware</option>
            <option value="tester">Tester</option>
          </select>
          <input
            aria-label="Search code"
            placeholder="Enter symbol or text"
            required
            value={q}
            onChange={(e) => set(e.target.value)}
          />
          <Button disabled={pending} type="submit">
            Search
          </Button>
        </div>
        <Notice>{error}</Notice>
        {hits?.length === 0 && <p>No matches</p>}
        {hits?.map((h, i) => (
          <Panel key={i} title={h.file + ' · ' + h.first}>
            <pre className="pad scroll">{h.text}</pre>
          </Panel>
        ))}
      </form>
    </details>
  )
}
function RemoveProject({ project, refresh }: Pick<Props, 'project' | 'refresh'>) {
  const { execute, error, pending } = useAction()
  return (
    <div>
      <Button
        variant="danger"
        disabled={pending}
        onClick={() => {
          if (
            confirm(
              'Remove ' +
                project.name +
                ', all runs, coverage and findings? Source files and exported artifacts stay on disk.',
            )
          )
            execute(async () => {
              await api('DELETE', 'projects/' + project.id)
              navigate(null)
              await refresh()
            })
        }}
      >
        Remove project
      </Button>
      <Notice>{error}</Notice>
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
      <Notice>{error}</Notice>
      <div className="actions">
        <Button type="submit" variant="primary" disabled={pending}>
          Save recording settings
        </Button>
      </div>
    </form>
  )
}
