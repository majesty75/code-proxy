// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { it, expect, vi } from 'vitest'
import type { SaveSettings } from './Cores'
import { Policy, importance } from './Policy'
import '../../test/dom'
import { settings as fixture } from '../../test/fixtures'

it('keeps the fallback available, requires normalized weights and saves a project policy', async () => {
  const user = userEvent.setup()
  const save = vi.fn<SaveSettings>().mockResolvedValue(undefined)
  const settings = fixture()
  render(<Policy settings={settings} save={save} problem="" />)
  expect(importance(settings.triage.weights, settings.triage.ratings.DEBUG)).toBe(77)
  const fallback = screen.getByRole('checkbox', { name: 'Genuine test gap' })
  expect(fallback.hasAttribute('disabled')).toBe(true)
  expect(screen.getByText('Unreachable from real entry points.', { exact: false })).toBeTruthy()
  const weight = screen.getByLabelText('Weight Field exposure')
  await user.clear(weight)
  const submit = screen.getByRole('button', { name: 'Save policy' })
  expect(submit.hasAttribute('disabled')).toBe(true)
  await user.type(weight, '25')
  await user.click(screen.getByRole('checkbox', { name: 'Dead code' }))
  await user.click(screen.getByRole('checkbox', { name: /into words/ }))
  await user.click(submit)
  expect(save).toHaveBeenCalledOnce()
  expect(save.mock.calls[0][0].triage.allowed).not.toContain('DEAD_CODE')
  expect(save.mock.calls[0][0].summary).toEqual({ enabled: false, minutes: 5 })
})

it('keeps the order of the areas, and removes the right one', async () => {
  const user = userEvent.setup()
  const save = vi.fn<SaveSettings>().mockResolvedValue(undefined)
  render(<Policy settings={fixture()} save={save} problem="" />)
  for (const [i, place] of ['recovery', 'vendor', '*_debug.cpp'].entries()) {
    await user.click(screen.getByRole('button', { name: 'Add area' }))
    await user.type(screen.getByLabelText('Area ' + (i + 1)), place)
  }
  await user.selectOptions(screen.getByLabelText('Importance of area 3'), 'low')
  await user.click(screen.getByRole('button', { name: 'Remove area 2' }))
  await user.click(screen.getByRole('button', { name: 'Save policy' }))
  expect(save.mock.calls[0][0].triage.areas).toEqual([
    { place: 'recovery', level: 'high' },
    { place: '*_debug.cpp', level: 'low' },
  ])
})
