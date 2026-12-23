export type Core = 'H0' | 'H1' | 'F' | 'M'
export type Image = 'H' | 'F' | 'M'
export type Kind = 'driver' | 'tester' | 'axf'
export const CORES: { id: Core; image: Image; does: string }[] = [
  { id: 'H0', image: 'H', does: 'Host commands' },
  { id: 'H1', image: 'H', does: 'Host IO and buffers' },
  { id: 'F', image: 'F', does: 'Routes work and services' },
  { id: 'M', image: 'M', does: 'Metadata and GC' },
]

export const STATUS: Record<Run['status'], string> = {
  running: 'Running', done: 'Finished', failed: 'Failed', stopped: 'Stopped', interrupted: 'Interrupted',
}

export interface Step { id: string; phase: string; title: string }
export interface Inputs {
  command: string
  core: Core
  driver: number | null
  tester: number | null
  /** Serial of the ADB device, or empty. */
  device: string
}
/** What a run used. Runs from an older version lack some of it. */
export interface Used {
  command: string
  core: Core
  picked?: Pick<Inputs, 'driver' | 'tester'> & Partial<Pick<Inputs, 'device'>>
  driver?: string
  tester?: string
  device?: string
  axf?: string
  source_root?: string
  cmm?: string
  export_format?: 'xml' | 'json'
}
export interface Run {
  id: number
  /** Null for runs from before there were projects. */
  project_id: number | null
  created: number
  finished: number | null
  status: 'running' | 'done' | 'failed' | 'stopped' | 'interrupted'
  message: string
  simulated: boolean
  inputs: Used
  result: Result
}
/** What a real run has found so far. Simulated runs have none of it. */
export interface Result {
  folder?: string
  files?: { name: string; size: number }[]
  burst?: { records: number; flow_errors?: number; fifo_overflows?: number; source_checked?: number; source_seen?: number }
  /** When the test will be stopped, in seconds. Only set while it runs. */
  deadline?: number | null
  records?: number
  test?: { ended: 'finished' | 'stopped' | 'timeout' | 'lost'; exit_code: number | null; passed: number; failed: number }
  trace?: { flow_errors: number | null; fifo_overflows: number | null }
  verdict?: 'accept' | 'hits_only' | 'quarantine'
  coverage?: { id: number; hits: number; new: number }
}
export interface RunEvent {
  id: number
  run_id: number
  ts: number
  step: string
  kind: 'start' | 'log' | 'done' | 'failed'
  node: string
  text: string
}
export interface Settings {
  export_format: 'xml' | 'json'
  cores: Record<Core, { cmm: string; launch: string; port: number }>
  timeout_minutes: number
  artifact_folder: string
  /** Save the recording itself, not only its coverage. */
  keep_trace: boolean
}
export interface StoredFile { id: number; kind: Kind; name: string; label: string; size: number; sha256: string; added: number }
export interface AxfStats {
  sizes: { code: number; read_only: number; read_write: number; zero_init: number }
  code_regions: { name: string }[]
  overlays: { start: number; end: number; regions: string[] }[]
  functions: number
  compile_units: number
  compilers: string[]
  source_lines: number
}
/** What the index of a source folder holds. */
export interface Indexed { files: number; functions: number; chunks: number; skipped: string[] }
export interface Project {
  id: number
  name: string
  source_root: string
  /** Source of the tester, or empty. */
  tester_root: string
  axfs: Partial<Record<Image, StoredFile & { stats: AxfStats | null }>>
  /** Drivers and testers, newest first. */
  files: StoredFile[]
  settings: Settings
  /** What is wrong with the CMM script of each core. Empty when it can be used. */
  cmm_problems: Record<Core, string>
  /** What the user picked for the next run. */
  inputs: Inputs
  state: 'preparing' | 'ready' | 'failed'
  progress: string
  problem: string
  prepared_at?: number
  sources?: Indexed | null
  tester_sources?: Indexed | null
  matches: Partial<Record<Image, { total: number; found: number; missing: string[]; ambiguous: string[] }>>
}
export interface State {
  demo: boolean
  can_pick: boolean
  steps: Step[]
  /** Newest first, as are the runs. */
  projects: Project[]
  runs: Run[]
  active: number | null
}
/** problem says why a device, or adb itself, cannot be used. */
export interface Devices { devices: { serial: string; model: string; problem: string }[]; problem: string }
export interface Problem { field: 'axf' | 'driver' | 'tester' | 'device' | 'trace32' | 'command'; text: string }
export interface Hit { file: string; kind: string; name: string; first: number; last: number; text: string }

export type LineState = 'hit' | 'partial' | 'missed' | 'unknown'
export type Counts = Record<LineState, number>
/** A core, or H for both cores that run the H image. */
export type View = Core | 'H'
/** ways: directions of all conditional branches, two for each. */
interface Numbers extends Counts { ways: number; ways_seen: number }
export interface CoverageSummary extends Numbers {
  /** Per core in view: was any recording of it complete? */
  cores: Partial<Record<Core, 'complete' | 'partial' | 'none'>>
  /** Why lines are unknown. */
  why: { overlay: number; recording: number }
  runs: { id: number; core: Core; name: string; added: number; complete: boolean; hits: number; new: number }[]
}
export interface ModuleRow extends Numbers { name: string; functions: number }
export interface FunctionRow extends Numbers { name: string; entry: number }
/** Consecutive source lines of a function. Lines without code have no state. */
export interface FunctionPart {
  file: string
  path: string
  /** False for code inlined from another file. */
  own: boolean
  changed: boolean
  lines: { line: number; text: string; state?: LineState; gap?: string; runs?: number[] }[]
}

async function request<T>(method: string, path: string, body?: BodyInit, headers?: HeadersInit): Promise<T> {
  const response = await fetch(`/api/${path}`, { method, body, headers })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `The harness answered with error ${response.status}`)
  }
  return data
}

export const api = <T,>(method: string, path: string, body?: unknown) =>
  body === undefined ? request<T>(method, path) : request<T>(method, path, JSON.stringify(body), { 'Content-Type': 'application/json' })

/** image: which AXF of the project it is. */
export const upload = (project: number, kind: Kind, file: File, image?: Image) =>
  request<StoredFile>('POST', `projects/${project}/files?${new URLSearchParams({ kind, name: file.name, ...(image && { image }) })}`, file)

export const importCoverage = (project: number, about: { core: Core; name: string; complete: boolean }, file: File) =>
  request<{ id: number }>('POST', `projects/${project}/coverage?${new URLSearchParams({ ...about, complete: String(about.complete) })}`, file)
