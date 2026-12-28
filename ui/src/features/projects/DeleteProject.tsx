import { useState } from 'react'
import { Button, Dialog, Notice, Toggle } from '../../components/ui'
import { navigate } from '../../app/navigation'
import { api, type Project, type Run } from '../../lib/api'
import { useAction } from '../../lib/async'
import { bytes, savedBytes } from '../../lib/run'

type Props = { project: Project; runs: Run[]; refresh: () => Promise<void>; close: () => void }

/** runs: those of this project. */
export function DeleteProject({ project, runs, refresh, close }: Props) {
  const [files, setFiles] = useState(false)
  const { execute, error, pending } = useAction()
  const size = savedBytes(runs)
  const remove = () =>
    execute(async () => {
      await api('DELETE', 'projects/' + project.id + (files ? '?files=true' : ''))
      close()
      navigate(null)
      await refresh()
    })
  return (
    <Dialog title={'Delete ' + project.name} close={close}>
      <div className="stack">
        <p>
          The settings, {runs.length === 1 ? '1 run' : runs.length + ' runs'}, coverage, findings and uploaded
          files of this project are deleted. This cannot be undone.
        </p>
        <p>The source folders are not touched.</p>
        {size > 0 && (
          <Toggle checked={files} onChange={setFiles} disabled={pending}>
            Also delete the files its runs saved on this PC ({bytes(size)})
          </Toggle>
        )}
        <Notice>{error}</Notice>
        <div className="actions">
          <Button onClick={close}>Cancel</Button>
          <Button variant="danger" disabled={pending} onClick={remove}>
            {pending ? 'Deleting…' : 'Delete project'}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
