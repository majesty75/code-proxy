import { FolderOpen } from 'lucide-react'
import { Button, Empty, Notice, Panel, Table } from '../../components/ui'
import { api, type Run } from '../../lib/api'
import { useAction } from '../../lib/async'
import { bytes } from '../../lib/run'

export function Artifacts({ run: r }: { run: Run }) {
  const { execute, error, pending } = useAction()
  const { files, folder } = r.result
  return (
    <Panel
      title="Artifacts"
      action={
        folder && (
          <Button disabled={pending} onClick={() => execute(() => api('POST', 'runs/' + r.id + '/open'))}>
            <FolderOpen />
            Open folder
          </Button>
        )
      }
    >
      {error && (
        <div className="pad">
          <Notice>{error}</Notice>
        </div>
      )}
      {files?.length ? (
        <Table columns={['File', 'Size']}>
          {files.map((f) => (
            <tr key={f.name}>
              <td>
                <code>{f.name}</code>
              </td>
              <td>{bytes(f.size)}</td>
            </tr>
          ))}
        </Table>
      ) : (
        <Empty>
          {r.simulated
            ? 'A simulated run saves no files.'
            : r.inputs.imported
              ? 'The harness keeps the imported export with the coverage of this run.'
              : 'No saved files'}
        </Empty>
      )}
      <details className="pad">
        <summary>Captured inputs</summary>
        <Table columns={['Setting', 'Value']}>
          {Object.entries(r.inputs)
            .filter(([, value]) => typeof value === 'string' && value)
            .map(([name, value]) => (
              <tr key={name}>
                <td>{r.inputs.imported && name === 'command' ? 'name' : name.replaceAll('_', ' ')}</td>
                <td>
                  <code>{String(value)}</code>
                </td>
              </tr>
            ))}
        </Table>
      </details>
    </Panel>
  )
}
