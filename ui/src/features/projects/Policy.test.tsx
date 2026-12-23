// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { it, expect, vi } from 'vitest'
import type { SaveSettings } from './Cores'
import { Policy, importance } from './Policy'
import { settings as fixture } from '../../test/fixtures'

it('keeps unknown available, requires normalized weights and saves a project policy', async () => {
  const user = userEvent.setup()
  const save = vi.fn<SaveSettings>().mockResolvedValue(undefined)
  const settings = fixture()
  render(<Policy settings={settings} save={save} problem="" />)
  expect(importance(settings.triage.weights, settings.triage.ratings.UNKNOWN)).toBe(77)
  const unknown = screen.getByRole('checkbox', { name: 'Reason unknown' })
  expect(unknown.hasAttribute('disabled')).toBe(true)
  const weight = screen.getByLabelText('Weight Field exposure')
  await user.clear(weight)
  const submit = screen.getByRole('button', { name: 'Save policy' })
  expect(submit.hasAttribute('disabled')).toBe(true)
  await user.type(weight, '25')
  await user.click(screen.getByRole('checkbox', { name: 'Missing host test' }))
  await user.click(screen.getByRole('checkbox', { name: /into words/ }))
  await user.click(submit)
  expect(save).toHaveBeenCalledOnce()
  expect(save.mock.calls[0][0].triage.allowed).not.toContain('HOST_TEST_GAP')
  expect(save.mock.calls[0][0].summary).toEqual({ enabled: false, minutes: 5 })
})
