import { useRef, useState } from 'react'
import { Trash2, Upload } from 'lucide-react'
import { Button, Empty, IconButton, Notice, Panel, Table } from '../../components/ui'
import {
  api,
  upload,
  type CodeMap,
  type Kind,
  type MapCheck,
  type Project,
  type StoredFile,
} from '../../lib/api'
import { useAction } from '../../lib/async'
import { bytes } from '../../lib/run'

type Props = { project: Project; refresh: () => Promise<void> }
function UploadButton({ kind, project, image, refresh }: Props & { kind: Kind; image?: string }) {
  const input = useRef<HTMLInputElement>(null)
  const { execute, error, pending } = useAction()
  const add = (file?: File) => {
    if (file)
      execute(async () => {
        await upload(project.id, kind, file, image)
        await refresh()
      })
  }
  return (
    <div
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault()
        add(e.dataTransfer.files[0])
      }}
    >
      <Button disabled={pending} onClick={() => input.current?.click()}>
        <Upload />
        {pending ? 'Uploading…' : 'Add ' + (image ? 'AXF' : kind)}
      </Button>
      <input
        hidden
        ref={input}
        type="file"
        onChange={(e) => {
          add(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      <Notice>{error}</Notice>
    </div>
  )
}
function Remove({ file, project, refresh }: Props & { file: StoredFile }) {
  const { pending, error, execute } = useAction()
  return (
    <>
      <IconButton
        label={'Remove ' + file.name}
        disabled={pending}
        onClick={() => {
          if (confirm('Remove ' + file.name + ' from this project?'))
            execute(async () => {
              await api('DELETE', 'projects/' + project.id + '/files/' + file.id)
              await refresh()
            })
        }}
      >
        <Trash2 />
      </IconButton>
      <Notice>{error}</Notice>
    </>
  )
}

export function Images(props: Props) {
  const p = props.project
  const images = [...new Set([...Object.values(p.settings.images), ...Object.keys(p.axfs)])]
  return (
    <div className="stack">
      {!images.length && <Empty>Assign an image key to a project core first.</Empty>}
      {images.map((image) => {
        const file = p.axfs[image],
          stats = file?.stats,
          match = p.matches[image]
        const cores = Object.keys(p.settings.cores).filter((c) => p.settings.images[c] === image)
        return (
          <Panel
            key={image}
            title={image + '　·　' + (cores.join(', ') || 'Unassigned')}
            action={
              file ? <Remove {...props} file={file} /> : <UploadButton {...props} image={image} kind="axf" />
            }
          >
            {file && (
              <div className="pad stack">
                <div className="between">
                  <strong>{file.name}</strong>
                  {bytes(file.size)}
                </div>
                <code>{file.sha256}</code>
                {stats && (
                  <p>
                    {stats.functions.toLocaleString()} functions　·　{stats.source_lines.toLocaleString()}{' '}
                    lines　·　{stats.overlays.length} overlays　·　{bytes(stats.sizes.code)} code
                  </p>
                )}
                {match && (
                  <details>
                    <summary>
                      {match.found} / {match.total} source files matched
                    </summary>
                    {[...match.missing, ...match.ambiguous].map((path, i) => (
                      <p key={i}>{path}</p>
                    ))}
                  </details>
                )}
                {p.maps[image] && <MapFigures key={file.id} project={p} image={image} map={p.maps[image]} />}
              </div>
            )}
          </Panel>
        )
      })}
    </div>
  )
}
function verdict({ recorded, checked, unexplained }: MapCheck) {
  const all = checked.toLocaleString() + (recorded ? ' functions that ran' : ' functions')
  if (!unexplained.length) return `All ${all} have a known caller, table entry or address.`
  return (
    `${unexplained.length.toLocaleString()} of ${all} have no known caller. ` +
    (recorded
      ? 'The map misses how they are reached.'
      : 'Some can be entry points, interrupts or unused code. After a recording, only functions that ran are checked.')
  )
}
/** What the harness knows about calls, and a check of it against what ran. */
function MapFigures({ project, image, map }: { project: Project; image: string; map: CodeMap }) {
  const [found, show] = useState<MapCheck>()
  const { execute, error, pending } = useAction()
  if (map.problem) return <Notice>{'Calls could not be read: ' + map.problem}</Notice>
  const figures: [number | undefined, string][] = [
    [map.calls, 'calls'],
    [map.addresses, 'function addresses in tables and code'],
    [map.indirect, 'calls through pointers'],
    [map.macros, 'macros'],
  ]
  return (
    <details>
      <summary>
        Code map　·　{figures.map(([n, what]) => (n ?? 0).toLocaleString() + ' ' + what).join('　·　')}
      </summary>
      <div className="stack">
        {map.missing?.map((text) => (
          <p key={text}>Not read: {text}</p>
        ))}
        <div>
          <Button
            disabled={pending}
            onClick={() =>
              execute(async () =>
                show(
                  await api<MapCheck>(
                    'GET',
                    'projects/' + project.id + '/code/unexplained?' + new URLSearchParams({ image }),
                  ),
                ),
              )
            }
          >
            Find functions without a caller
          </Button>
        </div>
        <Notice>{error}</Notice>
        {found && (
          <p role="status">
            {verdict(found)}
            {found.indirect > 0 && ` Only a pointer or a rule leads to ${found.indirect} of them.`}
          </p>
        )}
        {found?.unexplained.map((row, i) => (
          <code key={i}>
            {row.function} {row.file && '· ' + row.file + ':' + row.line}
          </code>
        ))}
      </div>
    </details>
  )
}
function Label({ file, refresh }: { file: StoredFile; refresh: () => Promise<void> }) {
  const [value, set] = useState(file.label)
  const { execute, error, pending } = useAction()
  return (
    <>
      <div className="row">
        <input
          aria-label={'Label for ' + file.name}
          placeholder="Enter file label"
          value={value}
          onChange={(e) => set(e.target.value)}
        />
        {value !== file.label && (
          <Button
            disabled={pending}
            onClick={() =>
              execute(async () => {
                await api('PUT', 'files/' + file.id, { label: value })
                await refresh()
              })
            }
          >
            Save label
          </Button>
        )}
      </div>
      <Notice>{error}</Notice>
    </>
  )
}
export function Binaries(props: Props) {
  return (
    <div className="stack">
      {(['driver', 'tester'] as const).map((kind) => {
        const files = props.project.files.filter((f) => f.kind === kind)
        return (
          <Panel
            key={kind}
            title={kind === 'driver' ? 'Drivers' : 'Testers'}
            action={<UploadButton {...props} kind={kind} />}
          >
            {files.length ? (
              <Table columns={['File', 'Shared label', 'Size', 'Remove']}>
                {files.map((f) => (
                  <tr key={f.id}>
                    <td>
                      <code title={f.sha256}>{f.name}</code>
                    </td>
                    <td>
                      <Label key={f.label} file={f} refresh={props.refresh} />
                    </td>
                    <td>{bytes(f.size)}</td>
                    <td>
                      <Remove {...props} file={f} />
                    </td>
                  </tr>
                ))}
              </Table>
            ) : (
              <Empty>No files added</Empty>
            )}
          </Panel>
        )
      })}
    </div>
  )
}
