import { useState } from 'react'
import { Folder, Plus, SlidersHorizontal, Trash2 } from 'lucide-react'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  Heading,
  IconButton,
  Input,
  Notice,
  Panel,
  Table,
  Toggle,
} from '../../components/ui'
import { api, type Project, type State } from '../../lib/api'
import { useAction } from '../../lib/async'
import { navigate } from '../../app/navigation'
import { started } from '../../lib/run'
import { DeleteProject } from './DeleteProject'

export function PathField({
  label,
  value,
  change,
  canPick,
  kind = 'folder',
  placeholder,
}: {
  label: string
  value: string
  change: (v: string) => void
  canPick: boolean
  kind?: 'folder' | 'cmm'
  placeholder?: string
}) {
  const { error, pending, execute } = useAction()
  return (
    <div>
      <div className="row path">
        <div className="grow">
          <Input
            label={label}
            placeholder={placeholder}
            spellCheck={false}
            value={value}
            onChange={(e) => change(e.target.value.replace(/^"(.*)"$/, '$1'))}
          />
        </div>
        {canPick && (
          <IconButton
            label={'Browse ' + label}
            disabled={pending}
            onClick={() =>
              execute(async () => {
                const { path } = await api<{ path: string | null }>('POST', 'pick', { kind })
                if (path) change(path)
              })
            }
          >
            <Folder />
          </IconButton>
        )}
      </div>
      <Notice>{error}</Notice>
    </div>
  )
}

export function ProjectList({ state, refresh }: { state: State; refresh: () => Promise<void> }) {
  const [creating, create] = useState(false)
  const [deleting, ask] = useState<Project>()
  const [name, setName] = useState('')
  const [source, setSource] = useState('')
  const [inherit, setInherit] = useState(false)
  const [query, search] = useState('')
  const { pending, execute, error } = useAction()
  const filtered = state.projects.filter((p) => p.name.toLowerCase().includes(query.toLowerCase()))
  const add = () =>
    execute(async () => {
      const { id } = await api<{ id: number }>('POST', 'projects', {
        name,
        source_root: source,
        empty_cores: !inherit,
      })
      await refresh()
      navigate({ project: id, page: 'setup' })
    })
  return (
    <>
      <Heading
        actions={
          <Button variant="primary" onClick={() => create(true)}>
            <Plus />
            New project
          </Button>
        }
      >
        Projects
      </Heading>
      <Panel
        title="Workspace"
        action={
          <input
            aria-label="Search projects"
            className="compact"
            placeholder="Enter project name"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
        }
      >
        {!filtered.length ? (
          <Empty>
            {query ? 'No matching projects' : 'Create a project to configure firmware and recording.'}
          </Empty>
        ) : (
          <Table columns={['Project', 'Cores', 'AXFs', 'Runs', 'Last run', 'Index', 'Actions']}>
            {filtered.map((p) => {
              const runs = state.runs.filter((r) => r.project_id === p.id)
              return (
                <tr key={p.id}>
                  <td>
                    <Button variant="link" onClick={() => navigate({ project: p.id, page: 'summary' })}>
                      {p.name}
                    </Button>
                    <small className="file-label" title={p.source_root}>
                      {p.source_root}
                    </small>
                  </td>
                  <td>{Object.keys(p.settings.cores).length}</td>
                  <td>{Object.keys(p.axfs).length}</td>
                  <td>{runs.length}</td>
                  <td>{runs.length ? started(runs[0].created) : '—'}</td>
                  <td>
                    <Badge tone={p.state === 'ready' ? 'ok' : p.state === 'failed' ? 'bad' : 'warn'}>
                      {p.state}
                    </Badge>
                  </td>
                  <td>
                    <IconButton
                      label={'Set up ' + p.name}
                      onClick={() => navigate({ project: p.id, page: 'setup' })}
                    >
                      <SlidersHorizontal />
                    </IconButton>
                    <IconButton label={'Delete ' + p.name} onClick={() => ask(p)}>
                      <Trash2 />
                    </IconButton>
                  </td>
                </tr>
              )
            })}
          </Table>
        )}
      </Panel>
      {deleting && (
        <DeleteProject
          project={deleting}
          runs={state.runs.filter((r) => r.project_id === deleting.id)}
          refresh={refresh}
          close={() => ask(undefined)}
        />
      )}
      {creating && (
        <Dialog title="New project" close={() => create(false)}>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault()
              add()
            }}
          >
            <Input label="Project name" required value={name} onChange={(e) => setName(e.target.value)} />
            <PathField
              label="Firmware source"
              placeholder="Enter source path"
              value={source}
              change={setSource}
              canPick={state.can_pick}
            />
            <Toggle checked={inherit} onChange={setInherit}>
              {state.projects.length
                ? 'Copy core and recording settings from ' + state.projects[0].name
                : 'Start with the legacy four-core configuration'}
            </Toggle>
            <Notice>{error}</Notice>
            <div className="actions">
              <Button onClick={() => create(false)}>Cancel</Button>
              <Button type="submit" variant="primary" disabled={pending || !name.trim() || !source}>
                Create project
              </Button>
            </div>
          </form>
        </Dialog>
      )}
    </>
  )
}
