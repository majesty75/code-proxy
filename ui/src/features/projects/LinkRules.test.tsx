// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'
import type { LinkJob, LinkRule } from '../../lib/api'
import { calls, serve } from '../../test/dom'
import { project, receipt } from '../../test/fixtures'
import { LinkRules, sentence } from './LinkRules'

const rule = (values: Partial<LinkRule> = {}, own: Partial<LinkRule['rule']> = {}): LinkRule => ({
  id: 4,
  state: 'proposed',
  reason: 'The macro loads an overlay first.',
  rule: {
    kind: 'wrapper',
    title: 'Overlay call',
    function: 'OVL_RUN',
    argument: 1,
    pointer: '',
    sender: '',
    field: '',
    table: '',
    enum: '',
    receiver: '',
    ...own,
  },
  detail: {
    links: 30,
    functions: 12,
    explains: ['GcCollect'],
    evidence: 'ovl.h:7',
    examples: [{ function: 'Gc', target: 'GcCollect', via: 'Overlay call', file: 'gc.cpp', line: 9 }],
  },
  ...values,
})
const job = (values: Partial<LinkJob> = {}): LinkJob => ({
  id: 1,
  project_id: 1,
  state: 'running',
  message: '',
  doing: 'Looking at Gc',
  usage: receipt(),
  ...values,
})
const figures = { pointer_calls: 210, with_target: 150 }
const path = 'GET projects/1/code/links'

it('says what a rule means in words', () => {
  expect(sentence(rule())).toBe('OVL_RUN calls the function in argument 2.')
  expect(sentence(rule({}, { kind: 'register', function: 'Start', pointer: 'pfDone' }))).toBe(
    'Start stores the function in argument 2. It is called later through pfDone.',
  )
  const dispatch = { kind: 'dispatch', argument: 0 } as const
  expect(sentence(rule({}, { ...dispatch, sender: 'Send', table: 'g_ipc' }))).toBe(
    'The value in argument 1 of Send selects a row of g_ipc.',
  )
  expect(sentence(rule({}, { ...dispatch, field: 'op', receiver: 'Run' }))).toBe(
    'The value written to op selects a case of the switch in Run.',
  )
  expect(sentence(rule({}, { ...dispatch, table: 'g_cmd' }))).toContain('from outside the firmware')
})

it('lets a person confirm or reject each rule', async () => {
  serve({ [path]: { figures, rules: [rule({ id: 3, state: 'confirmed' }, { title: 'Timer' }), rule()] } })
  const user = userEvent.setup()
  render(<LinkRules project={project()} job={null} problem="" />)
  const open = await screen.findByRole('region', { name: 'Overlay call' })
  expect(open.textContent).toContain('To confirm')
  expect(open.textContent).toContain('30 links to 12 functions')
  expect(within(open).getByText('gc.cpp:9')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Confirm Timer' })).toBeNull()
  await user.click(screen.getByRole('button', { name: 'Confirm Overlay call' }))
  await user.click(screen.getByRole('button', { name: 'Reject Timer' }))
  expect(calls.filter((c) => c.method === 'POST')).toEqual([
    { method: 'POST', path: 'projects/1/code/rules/4', body: { accept: true } },
    { method: 'POST', path: 'projects/1/code/rules/3', body: { accept: false } },
  ])
})

it('starts and stops the agent, and shows what it does', async () => {
  serve({ [path]: { figures, rules: [] } })
  const user = userEvent.setup()
  const view = render(<LinkRules project={project()} job={null} problem="" />)
  expect(await screen.findByText('No rules yet.')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Find rules' }))
  view.rerender(<LinkRules project={project()} job={job()} problem="" />)
  expect(screen.getByRole('status').textContent).toContain('Looking at Gc')
  await user.click(screen.getByRole('button', { name: 'Stop' }))
  expect(calls.filter((c) => c.method === 'POST').map((c) => c.path)).toEqual([
    'projects/1/code/links',
    'projects/1/code/links/stop',
  ])
  view.rerender(
    <LinkRules project={project()} job={job({ state: 'failed', message: 'Log in again' })} problem="" />,
  )
  expect(screen.getByRole('status').textContent).toContain('Log in again')
  view.rerender(<LinkRules project={project()} job={job({ project_id: 2 })} problem="" />)
  expect(screen.queryByRole('status')).toBeNull()
})

it('cannot start without an agent or an index', async () => {
  serve({ [path]: { figures: null, rules: [] } })
  const view = render(<LinkRules project={project()} job={null} problem="OpenCode is not installed" />)
  expect((await screen.findByRole('alert')).textContent).toBe('OpenCode is not installed')
  const button = () => screen.getByRole('button', { name: 'Find rules' }) as HTMLButtonElement
  expect(button().disabled).toBe(true)
  view.rerender(<LinkRules project={project({ state: 'preparing' })} job={null} problem="" />)
  expect(button().disabled).toBe(true)
})
