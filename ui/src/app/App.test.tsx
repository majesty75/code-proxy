// @vitest-environment jsdom
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'
import type { Run } from '../lib/api'
import { serve } from '../test/dom'
import { event, insights, run, state } from '../test/fixtures'
import { App } from './App'

class Stream {
  static last: Stream
  onopen?: () => void
  onerror?: () => void
  onmessage?: (e: { data: string }) => void
  constructor() {
    Stream.last = this
  }
  close() {}
}
const send = (data: unknown) => act(async () => Stream.last.onmessage?.({ data: JSON.stringify(data) }))
const live = (values: Partial<Run>) => run({ status: 'running', finished: null, ...values })

beforeEach(() => {
  vi.stubGlobal('EventSource', Stream)
  localStorage.clear()
  location.hash = ''
})
async function open(hash: string, answers = {}) {
  location.hash = hash
  serve({
    'GET state': state({ runs: [run()] }),
    'GET projects/1/insights': insights(),
    'GET runs/7': { run: run(), events: [event(1, { text: 'from the store' })] },
    ...answers,
  })
  render(<App />)
  await act(async () => Stream.last.onopen?.())
}

it('waits for the harness, then opens the projects', async () => {
  render(<App />)
  expect(screen.getByText('Connecting to the harness…')).toBeTruthy()
  serve({ 'GET state': state() })
  await act(async () => Stream.last.onopen?.())
  expect((await screen.findAllByText('Atlas')).length).toBeGreaterThan(0)
})

it('follows a run live, joins stored and new events, and says when the connection is lost', async () => {
  await open('1/7', { 'GET state': state({ runs: [live({})], active: 7 }) })
  await userEvent.click(await screen.findByRole('button', { name: 'Console' }))
  expect(await screen.findByText('from the store')).toBeTruthy()
  await send({ type: 'event', event: event(2, { text: 'from the stream' }) })
  await send({ type: 'event', event: event(2, { text: 'from the stream' }) })
  await send({ type: 'event', event: event(3, { run_id: 8, text: 'of another run' }) })
  expect(screen.getAllByText('from the stream')).toHaveLength(1)
  expect(screen.queryByText('of another run')).toBeNull()

  await userEvent.click(screen.getByRole('button', { name: 'Trace monitor' }))
  const samples = [0, 2, 4].map((t) => ({ t, records: t * 500, passed: 0, failed: 0 }))
  await send({ type: 'run', run: live({ result: { samples } }) })
  expect(screen.getByRole('img', { name: /Trace records per second/ })).toBeTruthy()

  await act(async () => Stream.last.onerror?.())
  expect(screen.getByRole('alert').textContent).toContain('Connection lost')
})

it('jumps to a run from the search and switches the theme', async () => {
  await open('1/summary')
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Light mode' }))
  expect(document.documentElement.dataset.theme).toBe('light')
  await user.click(screen.getByRole('button', { name: 'Search or jump' }))
  await user.type(screen.getByLabelText('Search'), 'tc_read')
  await user.click(screen.getByRole('button', { name: /#7 · / }))
  expect(location.hash).toBe('#1/7')
})

it('offers the list when a run does not exist', async () => {
  await open('1/99', { 'GET runs/99': new Error('Run not found') })
  expect(await screen.findByText('Run unavailable')).toBeTruthy()
})

it('covers a narrow page with the sidebar only until a page is chosen', async () => {
  const width = innerWidth
  const resize = (to: number) =>
    act(async () => {
      window.innerWidth = to
      window.dispatchEvent(new Event('resize'))
    })
  try {
    await open('1/summary')
    const user = userEvent.setup()
    expect(await screen.findByRole('navigation', { name: 'Project' })).toBeTruthy()
    await resize(700)
    expect(screen.queryByRole('navigation', { name: 'Project' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Toggle sidebar' }))
    await user.click(screen.getByRole('button', { name: 'Test runs' }))
    await act(async () => window.dispatchEvent(new Event('hashchange')))
    expect(screen.queryByRole('navigation', { name: 'Project' })).toBeNull()
    await resize(1200)
    expect(screen.getByRole('navigation', { name: 'Project' })).toBeTruthy()
  } finally {
    window.innerWidth = width
  }
})
