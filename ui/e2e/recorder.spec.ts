import { test, expect } from '@playwright/test'
import { resolve } from 'node:path'

test.afterEach(async ({ page }, info) => {
  if (info.status !== 'passed') console.log((await page.locator('body').innerText()).slice(-1500))
})
test.use({ channel: process.env.HARNESS_BROWSER ?? 'chrome', viewport: { width: 1500, height: 950 } })
test('a real run from the form to a TRACE32 that is blocked', async ({ page }) => {
  const url = process.env.HARNESS_REAL_URL
  if (!url) throw new Error('Use tests/workbench_ui.py for the isolated test environment')
  page.setDefaultTimeout(10000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  const click = (name: string) => page.getByRole('button', { name, exact: true }).first().click()
  const field = (label: string) => page.getByLabel(label, { exact: true })
  const state = page.getByRole('status').filter({ hasText: 'TRACE32' })
  const snapshot = async (name: string) => {
    if (process.env.HARNESS_SCREENSHOTS)
      await page.screenshot({ path: resolve(process.env.HARNESS_SCREENSHOTS, name + '.png') })
  }

  await page.goto(url + '/#1/new')
  // The only board, driver and tester are chosen by themselves. The check runs on the server.
  await expect(page.getByRole('combobox', { name: 'ADB device' })).toHaveValue('BOARD1')
  await field('Test command').fill('./Other -i tc_read')
  await expect(page.getByText(/The command does not start UfsTester/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Start test run' })).toBeDisabled()
  await field('Test command').fill('./UfsTester -i tc_read tc_write')
  await expect(page.getByText('Ready', { exact: true })).toBeVisible()
  await click('Start test run')

  await expect(state).toHaveText('TRACE32 · Waits for you')
  await expect(page.getByText(/line 2: STOP 4/).first()).toBeVisible()
  await expect(page.getByText('attached to F').first()).toBeVisible()
  await snapshot('trace32-waits')

  await expect(state).toHaveText('TRACE32 · Blocked by a message')
  await expect(page.getByText('TRACE32: debug port fail').first()).toBeVisible()
  await snapshot('trace32-blocked')
  await expect(page.getByRole('alert').filter({ hasText: 'waits for an answer' })).toBeVisible()
  await expect(state).toHaveCount(0)

  await click('Trace monitor')
  await expect(page.getByText('BOARD1', { exact: true })).toBeVisible()
  await expect(page.getByText('900,000').first()).toBeVisible()
  await click('Artifacts')
  await expect(page.getByText('tester.log')).toBeVisible()
  await click('Use again')
  await expect(field('Test command')).toHaveValue('./UfsTester -i tc_read tc_write')
  expect(errors).toEqual([])
})
