import { useState } from 'react'
import { Button, Dialog, Notice, Toggle } from '../../components/ui'
import { api, type Run } from '../../lib/api'
import { useAction } from '../../lib/async'
import { bytes, savedBytes } from '../../lib/run'

/** done: called once every run is deleted. */
export function DeleteRuns({ runs, close, done }: { runs: Run[]; close: () => void; done: () => void }) {
  const [files, setFiles] = useState(false)
  const { execute, error, pending } = useAction()
  const what = runs.length === 1 ? 'run #' + runs[0].id : runs.length + ' runs'
  const size = savedBytes(runs)
  const covered = runs.filter((r) => r.result.coverage).length
  const remove = () =>
    execute(async () => {
      for (const { id } of runs) await api('DELETE', 'runs/' + id + (files ? '?files=true' : ''))
      done()
    })
  return (
    <Dialog title={'Delete ' + what} close={close}>
      <div className="stack">
        <p>The log, results and summary are deleted. This cannot be undone.</p>
        {covered > 0 && (
          <p>
            {runs.length === 1 ? 'Its coverage is' : `The coverage of ${covered} of them is`} removed too.
            Lines that no other recording reached no longer count as covered.
          </p>
        )}
        {size > 0 && (
          <Toggle checked={files} onChange={setFiles} disabled={pending}>
            Also delete the saved files on this PC ({bytes(size)})
          </Toggle>
        )}
        <Notice>{error}</Notice>
        <div className="actions">
          <Button onClick={close}>Cancel</Button>
          <Button variant="danger" disabled={pending} onClick={remove}>
            {pending ? 'Deleting…' : 'Delete ' + what}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
