import {
  Activity,
  ChartNoAxesColumn,
  FlaskConical,
  History,
  LayoutDashboard,
  Plus,
  SlidersHorizontal,
  SquarePen,
} from 'lucide-react'
export const sections = {
  summary: { label: 'Project summary', icon: LayoutDashboard },
  new: { label: 'New test run', icon: Plus },
  history: { label: 'Test runs', icon: History },
  coverage: { label: 'Coverage', icon: ChartNoAxesColumn },
  review: { label: 'Gap review', icon: SquarePen },
  tests: { label: 'Test writer', icon: FlaskConical },
  impact: { label: 'Impact & quality', icon: Activity },
  setup: { label: 'Project setup', icon: SlidersHorizontal },
}
export type Page = keyof typeof sections | number
export type Navigate = (page: Page, filter?: string) => void
export type Place = { project: number; page: Page; filter?: string }
export const pages = Object.keys(sections) as (keyof typeof sections)[]
export function readPlace(): Place | null {
  const [id, page, filter] = location.hash.slice(1).split('/')
  if (!Number.isSafeInteger(Number(id)) || Number(id) < 1) return null
  const target =
    pages.find((p) => p === page) ??
    (Number.isSafeInteger(Number(page)) && Number(page) > 0 ? Number(page) : 'summary')
  return { project: Number(id), page: target, filter }
}
export function navigate(place: Place | null) {
  location.hash = place ? [place.project, place.page, place.filter].filter(Boolean).join('/') : ''
}

/** A place in the source that a link on another page points to. */
export type Target = { gap: string; module: string; function: string; entry: number }

/** A filter for the coverage pages: the view, and optionally what to open in it. */
export function viewFilter(view: string, target?: Target) {
  if (!target) return view
  const { gap, module, function: name, entry } = target
  return view + '~' + encodeURIComponent(JSON.stringify([gap, module, name, entry]))
}

export function readViewFilter(filter = ''): { view?: string; target?: Target } {
  const [view, packed] = filter.split('~')
  if (!packed) return { view: view || undefined }
  try {
    const [gap, module, name, entry] = JSON.parse(decodeURIComponent(packed)) as unknown[]
    if ([gap, module, name].every((v) => typeof v === 'string') && typeof entry === 'number')
      return { view, target: { gap, module, function: name, entry } as Target }
  } catch {
    // An address that was typed or cut off. The view is still useful.
  }
  return { view }
}
