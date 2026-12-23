import { api } from './api'

/** A path the user can type, with a native dialog when the desktop window offers one.
 * "Copy as path" in Windows adds quotes, so those are removed. */
export function PathInput({ label, value, kind = 'folder', canPick, onChange, placeholder }: {
  label: string
  value: string
  kind?: 'cmm' | 'folder'
  canPick: boolean
  onChange: (path: string) => void
  placeholder?: string
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <span className="path">
        <input value={value} spellCheck={false} placeholder={placeholder} onChange={(e) => onChange(e.target.value.replace(/^\s*"(.*)"\s*$/, '$1'))} />
        {canPick && (
          <button type="button" className="plain" onClick={() => api<{ path: string | null }>('POST', 'pick', { kind }).then(({ path }) => path && onChange(path))}>
            Browse…
          </button>
        )}
      </span>
    </label>
  )
}
