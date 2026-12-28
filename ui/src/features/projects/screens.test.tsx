// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import type { Settings } from '../../lib/api'
import { calls, serve } from '../../test/dom'
import { project, run, state } from '../../test/fixtures'
import type { SaveSettings } from './Cores'
import { CodeSearch } from './CodeSearch'
import { Cores } from './Cores'
import { Images } from './Files'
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
  render(<Setup project={project()} runs={[]} canPick={false} refresh={refresh} problem="" links={null} />)
  await user.click(screen.getByRole('button', { name: 'Recording' }))
  await user.click(screen.getByRole('checkbox', { name: 'Keep raw trace' }))
  expect(screen.queryByText(/only adds lines that ran/)).toBeNull()
  await user.click(screen.getByRole('checkbox', { name: 'Stop when the burst check finds FIFO overflows' }))
  expect(screen.getByText(/only adds lines that ran/)).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Save recording settings' }))
  expect(calls[0].body as Settings).toMatchObject({ keep_trace: false, check_fifo: false })
  expect((await screen.findByText('Settings saved')).getAttribute('role')).toBe('status')
})

it('shows why a project could not be prepared', () => {
  render(
    <Setup
      runs={[]}
      project={project({ state: 'failed', problem: 'no C or C++ files' })}
      canPick={false}
      refresh={refresh}
      problem=""
      links={null}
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

const axf = {
  id: 4,
  kind: 'axf' as const,
  name: 'F.axf',
  label: 'F.axf',
  size: 10,
  sha256: 'ab',
  added: 1,
  stats: null,
}

it('shows who reaches a function, and lets the user choose between two of the same name', async () => {
  const links = [
    {
      function: 'Forward',
      how: 'call',
      proof: 'binary',
      state: 'ran',
      line_state: 'missed',
      file: 'a.cpp',
      line: 8,
    },
  ]
  serve({
    'GET projects/1/code/function?q=Init&image=F': {
      name: 'Init',
      note: 'Several functions have this name',
      choose: [{ name: 'Init', file: 'b.cpp', first: 3, last: 4 }],
    },
    'GET projects/1/code/function?q=Init&file=b.cpp&line=3&image=F': {
      name: 'Init',
      file: 'b.cpp',
      first: 3,
      source: 'int Init()',
      state: 'ran',
      built_in: { F: 'own code' },
      callers: links,
      referenced_by: [],
    },
  })
  const user = userEvent.setup()
  render(<CodeSearch project={project({ axfs: { F: axf } })} />)
  await user.click(screen.getByText('Source search'))
  await user.selectOptions(screen.getByLabelText('Search for'), 'Function')
  await user.type(screen.getByLabelText('Search code'), 'Init')
  await user.click(screen.getByRole('button', { name: 'Search' }))
  await user.click(await screen.findByRole('button', { name: 'Init · b.cpp:3' }))
  expect((await screen.findByText('Forward')).closest('tr')?.textContent).toContain('binaryran line: missed')
})

it('checks the code map against coverage and says what it could not read', async () => {
  serve({
    'GET projects/1/code/unexplained': {
      indirect: 1,
      recorded: true,
      checked: 9,
      unexplained: [{ function: 'Lost', file: 'a.cpp', line: 2 }],
    },
  })
  const user = userEvent.setup()
  const maps = {
    F: { calls: 5, addresses: 2, indirect: 1, macros: 3, missing: ['Active macros: not listed'] },
  }
  render(<Images project={project({ axfs: { F: axf }, maps })} refresh={refresh} />)
  await user.click(screen.getByText(/Code map/))
  expect(screen.getByText('Not read: Active macros: not listed')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Find functions without a caller' }))
  expect((await screen.findByRole('status')).textContent).toContain(
    '1 of 9 functions that ran have no known caller',
  )
  expect(screen.getByRole('status').textContent).toContain('Only a pointer or a rule leads to 1 of them.')
  expect(screen.getByText(/Lost/).textContent).toContain('a.cpp:2')
})

it('shows which message starts a function, and that nobody sends it', async () => {
  const chosen = { value: 'IPC_MAP', function: 'OnMap', rule: 'IPC', file: 'ipc.cpp', line: 5 }
  serve({
    'GET projects/1/code/function': { name: 'OnMap', selected_by: [{ ...chosen, sent: 'no place found' }] },
    'GET projects/1/code/symbol': {
      name: 'IPC_MAP',
      definitions: [],
      selects: [{ ...chosen, sent: ['gc.cpp:7'] }],
    },
  })
  const user = userEvent.setup()
  render(<CodeSearch project={project({ axfs: { F: axf } })} />)
  await user.click(screen.getByText('Source search'))
  await user.selectOptions(screen.getByLabelText('Search for'), 'Function')
  await user.type(screen.getByLabelText('Search code'), 'OnMap')
  await user.click(screen.getByRole('button', { name: 'Search' }))
  expect((await screen.findByText('no place found')).closest('tr')?.textContent).toContain('IPC_MAPOnMapIPC')
  await user.selectOptions(screen.getByLabelText('Search for'), 'Variable, macro or type')
  await user.click(screen.getByRole('button', { name: 'Search' }))
  expect((await screen.findByText('gc.cpp:7')).closest('tr')?.textContent).toContain('OnMap')
})

it('deletes a project from the list, and its files only when asked', async () => {
  const user = userEvent.setup()
  const saved = run({ result: { folder: '/runs/1', files: [{ name: 'trace.sad', size: 3 * 1024 ** 3 }] } })
  render(<ProjectList state={state({ runs: [saved, run({ id: 8, project_id: 2 })] })} refresh={refresh} />)
  await user.click(screen.getByRole('button', { name: 'Delete Atlas' }))
  expect(screen.getByRole('dialog').textContent).toContain('1 run, coverage')
  await user.click(screen.getByRole('checkbox', { name: /3\.0 GB/ }))
  await user.click(screen.getByRole('button', { name: 'Delete project' }))
  expect(calls.map((c) => c.method + ' ' + c.path)).toEqual(['DELETE projects/1?files=true'])
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('says why a project cannot be deleted', async () => {
  serve({ 'DELETE projects/1': new Error('Wait until the active run has ended') })
  const user = userEvent.setup()
  render(<Setup project={project()} runs={[]} canPick={false} refresh={refresh} problem="" links={null} />)
  await user.click(screen.getByRole('button', { name: 'Delete project' }))
  const dialog = screen.getByRole('dialog')
  await user.click(within(dialog).getByRole('button', { name: 'Delete project' }))
  expect((await within(dialog).findByRole('alert')).textContent).toBe('Wait until the active run has ended')
})
