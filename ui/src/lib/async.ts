import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'

export const message = (e: unknown) => (e instanceof Error ? e.message : 'Unexpected error')

export function useAction() {
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const lock = useRef(false)
  const execute = useCallback(async (action: () => Promise<unknown>) => {
    if (lock.current) return
    lock.current = true
    setError('')
    setPending(true)
    try {
      await action()
    } catch (e) {
      setError(message(e))
    } finally {
      lock.current = false
      setPending(false)
    }
  }, [])
  return { error, pending, execute }
}

export function useRead<T>(path: string | null, version: number | string = 0) {
  const [result, setResult] = useState<{ path: string; data?: T; error?: string }>()
  useEffect(() => {
    if (!path) return
    let stale = false
    api<T>('GET', path).then(
      (data) => {
        if (!stale) setResult({ path, data })
      },
      (e) => {
        if (!stale) setResult({ path, error: message(e) })
      },
    )
    return () => {
      stale = true
    }
  }, [path, version])
  return result?.path === path ? result : { data: undefined, error: undefined }
}
