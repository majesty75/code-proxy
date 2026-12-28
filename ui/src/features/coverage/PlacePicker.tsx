import { useState } from 'react'
import { type GapPlaces } from '../../lib/api'
import { fileName } from '../../lib/run'
import { sorted } from '../../lib/sort'
import { noun } from '../runs/metrics'

type Option = { value: string; label: string; group: string }
const ask = (place: Record<string, string>) => new URLSearchParams(place).toString()

/** Names that occur twice in a group get a detail, so that they can be told apart. */
function options(rows: { value: string; name: string; detail: string; group: string; gaps: number }[]) {
  const seen = new Map<string, number>()
  const key = (r: (typeof rows)[number]) => r.group + '\n' + r.name
  for (const r of rows) seen.set(key(r), (seen.get(key(r)) ?? 0) + 1)
  return rows.map((r): Option => ({
    value: r.value,
    group: r.group,
    label: r.name + ((seen.get(key(r)) ?? 0) > 1 ? ' · ' + r.detail : '') + ' · ' + noun(r.gaps, 'gap'),
  }))
}

const files = (places: GapPlaces) =>
  options(
    sorted(places.files, (f) => fileName(f.file), false).map((f) => ({
      value: ask({ file: f.file }),
      name: fileName(f.file),
      detail: f.file,
      group: '',
      gaps: f.gaps,
    })),
  )

const functions = (places: GapPlaces) =>
  options(
    places.functions.map((f) => ({
      value: ask({ module: f.module, function: f.function, entry: String(f.entry) }),
      name: f.function || 'Outside functions',
      detail: '0x' + f.entry.toString(16).toUpperCase(),
      group: f.module || 'Outside modules',
      gaps: f.gaps,
    })),
  )

/** Two lists: what to choose, and then which one. pick gets the query of the place, or nothing for all gaps. */
export function PlacePicker({
  places,
  value,
  pick,
}: {
  places: GapPlaces | undefined
  value: string
  pick: (query: string) => void
}) {
  const [kind, choose] = useState<'' | 'function' | 'file'>('')
  const found = !places || !kind ? [] : kind === 'file' ? files(places) : functions(places)
  const entry = (o: Option) => (
    <option key={o.value} value={o.value}>
      {o.label}
    </option>
  )
  return (
    <>
      <select
        aria-label="Find gaps by"
        value={kind}
        disabled={!places?.files.length}
        onChange={(e) => {
          const next = e.target.value
          choose(next === 'function' || next === 'file' ? next : '')
          pick('')
        }}
      >
        <option value="">All files and functions</option>
        <option value="function">By function</option>
        <option value="file">By file</option>
      </select>
      {kind && (
        <select
          aria-label={kind === 'file' ? 'File' : 'Function'}
          value={value}
          onChange={(e) => pick(e.target.value)}
        >
          <option value="">
            {kind === 'file' ? 'All files' : 'All functions'} · {found.length}
          </option>
          {/* A recording can close the last gap of the chosen place. */}
          {value && !found.some((o) => o.value === value) && <option value={value}>No gaps left</option>}
          {kind === 'file'
            ? found.map(entry)
            : [...new Set(found.map((o) => o.group))].map((group) => (
                <optgroup key={group} label={group}>
                  {found.filter((o) => o.group === group).map(entry)}
                </optgroup>
              ))}
        </select>
      )}
    </>
  )
}
