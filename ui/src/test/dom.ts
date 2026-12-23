/** What jsdom lacks, and a server that answers from a table. Import it in tests of screens. */
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

type Call = { method: string; path: string; body: unknown }
let answers: Record<string, unknown> = {}
export let calls: Call[] = []

/** answers: by method and path, such as "GET devices". An Error becomes a failed request. */
export function serve(next: Record<string, unknown>) {
  answers = next
}

beforeEach(() => {
  answers = {}
  calls = []
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const path = url.replace('/api/', '')
    const method = init?.method ?? 'GET'
    const body: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body
    calls.push({ method, path, body })
    const key = method + ' ' + path
    const found = answers[key] ?? answers[key.split('?')[0]]
    if (found instanceof Error) return Response.json({ detail: found.message }, { status: 422 })
    return Response.json(found ?? null)
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
