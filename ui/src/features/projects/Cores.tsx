import { useState } from 'react'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { Badge, Button, Dialog, Empty, IconButton, Input, Notice, Panel, Table } from '../../components/ui'
import type { Project, Settings } from '../../lib/api'
import { fileName } from '../../lib/run'
import { PathField } from './ProjectList'

export type SaveSettings = (value: Settings) => Promise<void>
type CoreDraft = Settings['cores'][string] & { id: string; image: string; description: string }
export function Cores({
  project: p,
  save,
  canPick,
}: {
  project: Project
  save: SaveSettings
  canPick: boolean
}) {
  const s = p.settings
  const [draft, set] = useState<CoreDraft>()
  const [editing, edit] = useState(false)
  const [query, search] = useState('')
  const [error, fail] = useState('')
  const [pending, wait] = useState(false)
  const keys = Object.keys(s.cores).filter((k) =>
    (k + ' ' + s.descriptions[k]).toLowerCase().includes(query.toLowerCase()),
  )
  function open(id = '') {
    edit(!!id)
    fail('')
    set({
      id,
      description: s.descriptions[id] ?? '',
      image: s.images[id] ?? '',
      ...(s.cores[id] ?? { cmm: '', launch: '', port: 20000 }),
    })
  }
  async function apply(next: Settings) {
    wait(true)
    fail('')
    try {
      await save(next)
      set(undefined)
    } catch (e) {
      fail(e instanceof Error ? e.message : 'Could not save core')
    } finally {
      wait(false)
    }
  }
  function submit() {
    if (!draft) return
    const { id, description, image, ...core } = draft
    if (!editing && Object.hasOwn(s.cores, id)) {
      fail('This core ID is already in use')
      return
    }
    void apply({
      ...s,
      cores: { ...s.cores, [id]: core },
      images: { ...s.images, [id]: image },
      descriptions: { ...s.descriptions, [id]: description },
    })
  }
  function remove(id: string) {
    if (!confirm('Remove ' + id + ' from this project? Existing runs keep their recorded configuration.'))
      return
    const next = structuredClone(s)
    delete next.cores[id]
    delete next.images[id]
    delete next.descriptions[id]
    void apply(next)
  }
  return (
    <div className="stack">
      <div className="between">
        <h2>
          Project cores　<small>{Object.keys(s.cores).length}</small>
        </h2>
        <div className="row">
          <input
            placeholder="Enter core name"
            aria-label="Search cores"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <Button disabled={pending} variant="primary" onClick={() => open()}>
            <Plus />
            Add core
          </Button>
        </div>
      </div>
      {!draft && <Notice>{error}</Notice>}
      <Panel>
        {!keys.length ? (
          <Empty>{query ? 'No matching cores' : 'Add a core to link an image and recording script.'}</Empty>
        ) : (
          <Table columns={['Core', 'AXF file', 'CMM script', 'Port', 'Status', 'Actions']}>
            {keys.map((id) => {
              const core = s.cores[id],
                image = s.images[id],
                file = p.axfs[image]
              const problem =
                p.cmm_problems[id] ||
                (!file ? 'No AXF' : !file.stats ? 'AXF unavailable' : !core.launch ? 'No launch command' : '')
              return (
                <tr key={id}>
                  <td>
                    <strong>{id}</strong>
                    <small>{s.descriptions[id]}</small>
                  </td>
                  <td>
                    <code>{file?.name ?? image}</code>
                  </td>
                  <td>
                    <code title={core.cmm}>{fileName(core.cmm) || '—'}</code>
                  </td>
                  <td>
                    <code>{core.port}</code>
                  </td>
                  <td>
                    <Badge tone={problem ? 'warn' : 'ok'}>{problem || 'Ready'}</Badge>
                  </td>
                  <td>
                    <div className="row">
                      <IconButton disabled={pending} label={'Edit ' + id} onClick={() => open(id)}>
                        <Pencil />
                      </IconButton>
                      <IconButton disabled={pending} label={'Remove ' + id} onClick={() => remove(id)}>
                        <Trash2 />
                      </IconButton>
                    </div>
                  </td>
                </tr>
              )
            })}
          </Table>
        )}
      </Panel>
      {draft && (
        <Dialog title={editing ? 'Edit core' : 'Add core'} close={() => set(undefined)}>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault()
              submit()
            }}
          >
            <div className="grid">
              <Input
                label="Core ID"
                required
                disabled={editing}
                pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,47}"
                value={draft.id}
                onChange={(e) => set({ ...draft, id: e.target.value })}
              />
              <Input
                required
                label="Image key"
                list="images"
                value={draft.image}
                onChange={(e) => set({ ...draft, image: e.target.value })}
              />
            </div>
            <datalist id="images">
              {[...new Set(Object.values(s.images))].map((i) => (
                <option key={i}>{i}</option>
              ))}
            </datalist>
            <Input
              label="Description"
              value={draft.description}
              onChange={(e) => set({ ...draft, description: e.target.value })}
            />
            <PathField
              label="CMM script"
              placeholder="Enter script path"
              value={draft.cmm}
              kind="cmm"
              canPick={canPick}
              change={(cmm) => set({ ...draft, cmm })}
            />
            <Input
              label="TRACE32 launch command"
              value={draft.launch}
              onChange={(e) => set({ ...draft, launch: e.target.value })}
            />
            <Input
              label="Port"
              type="number"
              required
              min={1}
              max={65535}
              value={draft.port || ''}
              onChange={(e) => set({ ...draft, port: Number(e.target.value) })}
            />
            <Notice>{error}</Notice>
            <div className="actions">
              <Button onClick={() => set(undefined)}>Cancel</Button>
              <Button type="submit" disabled={pending} variant="primary">
                Save core
              </Button>
            </div>
          </form>
        </Dialog>
      )}
    </div>
  )
}
