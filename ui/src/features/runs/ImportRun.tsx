import { useState } from 'react'
import { Button, Dialog, Input, Notice, Select, Toggle } from '../../components/ui'
import { importRun, type Project } from '../../lib/api'
import { useAction } from '../../lib/async'

/** Cores with an AXF file. An export only fits the build that it was recorded with. */
export const importable = (p: Project) =>
  Object.keys(p.settings.cores).filter((c) => p.axfs[p.settings.images[c]])

/** A test run that was recorded without the harness. done gets its ID. */
export function ImportRun({
  project: p,
  close,
  done,
}: {
  project: Project
  close: () => void
  done: (run: number) => void
}) {
  const cores = importable(p)
  const [core, pick] = useState(cores.includes(p.inputs.core) ? p.inputs.core : cores[0])
  const [name, set] = useState('')
  const [file, choose] = useState<File>()
  const [complete, check] = useState(false)
  const { execute, pending, error } = useAction()
  return (
    <Dialog title="Import test run" close={close}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault()
          if (file)
            execute(async () => {
              const about = { core, name, file: file.name, complete }
              done((await importRun(p.id, about, file)).id)
            })
        }}
      >
        <p>For a recording made by hand in TRACE32. It becomes a test run with only its coverage.</p>
        <Select label="Core" value={core} onChange={(e) => pick(e.target.value)}>
          {cores.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </Select>
        <Input label="ListLine XML" type="file" accept=".xml" onChange={(e) => choose(e.target.files?.[0])} />
        <Input
          label="Run name"
          placeholder="Enter the test command or a name"
          value={name}
          onChange={(e) => set(e.target.value)}
        />
        <Toggle checked={complete} onChange={check}>
          Full capture with no trace errors or overflow
        </Toggle>
        <small>Only a full capture proves that a line did not run. Without one there are no gaps.</small>
        <Notice>{error}</Notice>
        <Button type="submit" disabled={pending || !file} variant="primary">
          {pending ? 'Importing…' : 'Import'}
        </Button>
      </form>
    </Dialog>
  )
}
