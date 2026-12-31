// @vitest-environment jsdom
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import type { Navigate } from '../../app/navigation'
import type { StoredFile } from '../../lib/api'
import { calls, serve } from '../../test/dom'
import { project, receipt, run, settings } from '../../test/fixtures'
import { History } from './History'
import { NewRun } from './NewRun'

const refresh = async () => {}
const file = (id: number, kind: StoredFile['kind'], name: string): StoredFile => ({
  id,
  kind,
  name,
  label: name,
  size: 1,
  sha256: 'a' + id,
  added: 1,
})
const ready = project({ files: [file(1, 'driver', 'ufs.ko'), file(2, 'tester', 'UfsTester')] })

it('filters the test runs and says when none match', async () => {
  const user = userEvent.setup()
  const go = vi.fn<Navigate>()
  const failed = run({ id: 8, status: 'failed', inputs: { core: 'DSP0', command: 'erase' } })
  render(<History project={ready} runs={[failed, run({ result: { usage: receipt() } })]} go={go} />)
  expect(screen.getAllByRole('row')).toHaveLength(3)
  await user.selectOptions(screen.getByLabelText('Filter status'), 'Failures')
  expect(screen.getAllByRole('row')).toHaveLength(2)
  await user.click(screen.getByRole('button', { name: '#8' }))
  expect(go).toHaveBeenCalledWith(8)
  await user.type(screen.getByLabelText('Search runs'), 'read')
  expect(screen.getByText('No matching runs')).toBeTruthy()
})

it('deletes the selected runs that the page shows, but no active one', async () => {
  const user = userEvent.setup()
  const files = [{ name: 'results.xml', size: 2048 }]
  const coverage = { id: 1, hits: 5, new: 5, before: 0, after: 5, total: 9 }
  const runs = [
    run({ id: 9, status: 'running', finished: null }),
    run({ id: 8, status: 'failed', message: 'x' }),
    run({ result: { folder: '/runs/7', files, coverage } }),
  ]
  render(<History project={ready} runs={runs} go={() => {}} />)
  const button = () => screen.getByRole<HTMLButtonElement>('button', { name: /^Delete selected/ })
  expect(button().disabled).toBe(true)
  expect(screen.getByRole<HTMLInputElement>('checkbox', { name: 'Select run #9' }).disabled).toBe(true)
  await user.click(screen.getByRole('checkbox', { name: 'Select all 2' }))
  await user.selectOptions(screen.getByLabelText('Filter status'), 'Failures')
  expect(button().textContent).toContain('(1)')
  await user.selectOptions(screen.getByLabelText('Filter status'), '')
  await user.click(button())
  expect(screen.getByText(/The coverage of 1 of them is removed too/)).toBeTruthy()
  await user.click(screen.getByRole('checkbox', { name: /2\.0 KB/ }))
  await user.click(screen.getByRole('button', { name: 'Delete 2 runs' }))
  expect(calls.map((c) => c.path)).toEqual(['runs/8?files=true', 'runs/7?files=true'])
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('starts a run once the checks pass, with the only files and device chosen', async () => {
  serve({
    'GET devices': { devices: [{ serial: 'BOARD1', model: 'EVB', problem: '' }], problem: '' },
    'POST projects/1/check': [],
    'POST projects/1/runs': { id: 12 },
  })
  const user = userEvent.setup()
  const go = vi.fn<Navigate>()
  render(<NewRun project={ready} demo={false} go={go} refresh={refresh} />)
  const start = screen.getByRole<HTMLButtonElement>('button', { name: 'Start test run' })
  expect(start.disabled).toBe(true)
  await user.type(screen.getByLabelText('Test command'), './UfsTester -i tc_read')
  await waitFor(() => expect(start.disabled).toBe(false))
  await user.click(start)
  expect(go).toHaveBeenCalledWith(12)
  expect(calls.at(-1)!.body).toMatchObject({ core: 'F', driver: 1, tester: 2, device: 'BOARD1' })
})

it('lists what is missing and keeps the start locked', async () => {
  serve({
    'GET devices': { devices: [], problem: 'adb was not found' },
    'POST projects/1/check': [{ field: 'axf', text: 'Add the F AXF file' }],
  })
  render(<NewRun project={ready} demo={false} go={() => {}} refresh={refresh} />)
  expect(await screen.findByText('Add the F AXF file')).toBeTruthy()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Start test run' }).disabled).toBe(true)
})

it('sends a project without cores to its setup', async () => {
  const go = vi.fn<Navigate>()
  const empty = project({ settings: settings({ cores: {}, images: {} }) })
  render(<NewRun project={empty} demo go={go} refresh={refresh} />)
  expect(screen.getByText('Configure a project core first.')).toBeTruthy()
})

it('imports a test run and opens it, once a core has an AXF', async () => {
  serve({ 'POST projects/1/runs/import': { id: 21 } })
  const user = userEvent.setup()
  const go = vi.fn<Navigate>()
  const imported = run({ id: 20, inputs: { core: 'F', command: 'Night test', imported: true } })
  const button = () => screen.getByRole<HTMLButtonElement>('button', { name: 'Import test run' })
  const view = render(<History project={ready} runs={[imported, run()]} go={go} />)
  expect(button().disabled).toBe(true)
  expect(screen.getByText('1 imported')).toBeTruthy()
  await user.selectOptions(screen.getByLabelText('Filter status'), 'Imported')
  expect(screen.getAllByRole('row')).toHaveLength(2)

  const withAxf = { ...ready, axfs: { F: { ...file(3, 'axf', 'F.axf'), stats: null } } }
  view.rerender(<History project={withAxf} runs={[imported]} go={go} />)
  await user.click(button())
  await user.upload(screen.getByLabelText('ListLine XML'), new File(['<x/>'], 'fcore.xml'))
  await user.type(screen.getByLabelText('Run name'), 'Idle')
  await user.click(screen.getByRole('checkbox', { name: /Full capture/ }))
  await user.click(screen.getByRole('button', { name: 'Import' }))
  await waitFor(() => expect(go).toHaveBeenCalledWith(21))
  expect(calls.at(-1)!.path).toBe('projects/1/runs/import?core=F&name=Idle&file=fcore.xml&complete=true')
})
