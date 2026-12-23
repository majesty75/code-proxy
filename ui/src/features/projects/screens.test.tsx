// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import type { Settings } from '../../lib/api'
import { calls, serve } from '../../test/dom'
import { project, state } from '../../test/fixtures'
import type { SaveSettings } from './Cores'
import { Cores } from './Cores'
import { ProjectList } from './ProjectList'
import { Setup } from './Setup'

const refresh = async () => {}

it('adds a core to the project and refuses a second one with its name', async () => {
  const user = userEvent.setup()
  const save = vi.fn<SaveSettings>().mockResolvedValue(undefined)
  render(<Cores project={project()} save={save} canPick={false} />)
  await user.click(screen.getByRole('button', { name: 'Add core' }))
  await user.type(screen.getByLabelText('Core ID'), 'F')
  await user.type(screen.getByLabelText('Image key'), 'DSP')
  await user.click(screen.getByRole('button', { name: 'Save core' }))
  expect(screen.getByRole('alert').textContent).toContain('already in use')
  await user.type(screen.getByLabelText('Core ID'), '2')
  await user.click(screen.getByRole('button', { name: 'Save core' }))
  const saved = save.mock.calls[0][0]
  expect([Object.keys(saved.cores), saved.images.F2]).toEqual([['F', 'F2'], 'DSP'])
})

it('removes a core only after a confirmation, and keeps the original on failure', async () => {
  const user = userEvent.setup()
  const save = vi.fn<SaveSettings>().mockRejectedValue(new Error('Wait for this run to finish'))
  const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true)
  render(<Cores project={project()} save={save} canPick={false} />)
  await user.click(screen.getByRole('button', { name: 'Remove F' }))
  expect(save).not.toHaveBeenCalled()
  await user.click(screen.getByRole('button', { name: 'Remove F' }))
  expect(ask).toHaveBeenCalledTimes(2)
  expect((await screen.findByRole('alert')).textContent).toBe('Wait for this run to finish')
  expect(screen.getByText('Flash core')).toBeTruthy()
})

it('saves the recording settings of the project', async () => {
  serve({ 'PUT projects/1/settings': null })
  const user = userEvent.setup()
  render(<Setup project={project()} canPick={false} refresh={refresh} problem="" />)
  await user.click(screen.getByRole('button', { name: 'Recording' }))
  await user.click(screen.getByRole('checkbox', { name: 'Keep raw trace' }))
  await user.click(screen.getByRole('button', { name: 'Save recording settings' }))
  expect((calls[0].body as Settings).keep_trace).toBe(false)
  expect((await screen.findByText('Settings saved')).getAttribute('role')).toBe('status')
})

it('shows why a project could not be prepared', () => {
  render(
    <Setup
      project={project({ state: 'failed', problem: 'no C or C++ files' })}
      canPick={false}
      refresh={refresh}
      problem=""
    />,
  )
  expect(screen.getByRole('alert').textContent).toBe('no C or C++ files')
})

it('creates the first project', async () => {
  serve({ 'POST projects': { id: 3 } })
  const user = userEvent.setup()
  render(<ProjectList state={state({ projects: [] })} refresh={refresh} />)
  await user.click(screen.getAllByRole('button', { name: 'New project' })[0])
  await user.type(screen.getByLabelText('Project name'), 'Atlas')
  await user.type(screen.getByLabelText('Firmware source'), '/firmware')
  await user.click(screen.getByRole('button', { name: 'Create project' }))
  expect(calls[0]).toMatchObject({ path: 'projects', body: { name: 'Atlas', source_root: '/firmware' } })
})
