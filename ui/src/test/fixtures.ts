/** Complete values of the contracts, for the tests of screens. */
import type { Insights, Project, Receipt, Run, RunEvent, Settings, State, Step, Triage } from '../lib/api'
import { CHOSEN } from '../lib/causes'

export const receipt = (values: Partial<Receipt> = {}): Receipt => ({
  input: 100,
  output: 20,
  cached: 40,
  attempts: 1,
  reported: 1,
  partial: false,
  ...values,
})

export const settings = (values: Partial<Settings> = {}): Settings => ({
  cores: { F: { cmm: '/lab/attach.cmm', launch: 't32marm', port: 20000 } },
  images: { F: 'F' },
  descriptions: { F: 'Flash core' },
  keep_trace: true,
  check_fifo: true,
  timeout_minutes: 10,
  artifact_folder: '',
  export_format: 'xml',
  baseline: { manual: null, assisted: null, stages: {} },
  rates: { currency: 'USD', input: null, cached: null, output: null },
  summary: { enabled: true, minutes: 5 },
  tests: { macro: '', minutes: 20, tries: 3 },
  triage: {
    model: '',
    minutes: 10,
    allowed: CHOSEN,
    limit: 10,
    parallel: 3,
    areas: [],
    skip: [],
    smallest: 1,
    automatic: false,
    ratings: Object.fromEntries(CHOSEN.map((key) => [key, [5, 3, 4, 2]])) as Triage['ratings'],
    weights: [40, 25, 20, 15],
  },
  ...values,
})

export const project = (values: Partial<Project> = {}): Project => ({
  id: 1,
  name: 'Atlas',
  source_root: '/firmware',
  tester_root: '',
  axfs: {},
  files: [],
  settings: settings(),
  cmm_problems: {},
  inputs: { command: '', core: 'F', driver: null, tester: null, device: '' },
  state: 'ready',
  progress: '',
  problem: '',
  matches: {},
  maps: {},
  ...values,
})

export const run = (values: Partial<Run> = {}): Run => ({
  id: 7,
  project_id: 1,
  created: 1000,
  finished: 1120,
  status: 'done',
  message: 'Coverage merged.',
  simulated: false,
  inputs: { core: 'F', command: './UfsTester -i tc_read', tester: 'UfsTester', device: 'BOARD1' },
  result: {},
  ...values,
})

export const insights = (values: Partial<Insights> = {}): Insights => ({
  reached: 0,
  total: 0,
  missing: [],
  review: 0,
  open: 0,
  trend: [],
  usage: receipt({ input: 0, output: 0, cached: 0, attempts: 0, reported: 0 }),
  agents: {},
  operations: {
    captures: { clean: 0, attempts: 0 },
    closures: { closed: 0, verified: 0, critical: 0 },
    board: { lines: 0, hours: 0, runs: 0 },
    repeat: { confirmed: 0, reached: 0 },
    exclusions: { contradicted: 0, decided: 0 },
    diagnosis: { median_minutes: null, runs: 0 },
    cost: { currency: 'USD', total: null, per_gap: null, partial: false },
  },
  quality: { accepted: 0, rejected: 0, pending: 0, reviewed: 0, by_run: {}, confidence: {} },
  ...values,
})

export const STEPS: Step[] = [
  { id: 'board', phase: 'Board', title: 'Find board' },
  { id: 'burst', phase: 'Trace check', title: 'Check 1 s burst' },
  { id: 'record', phase: 'Recording', title: 'Record test' },
  { id: 'coverage', phase: 'Coverage', title: 'Check and merge coverage' },
  { id: 'triage', phase: 'Triage', title: 'Classify gaps' },
  { id: 'review', phase: 'Summary', title: 'Summarize the run' },
]

export const event = (id: number, values: Partial<RunEvent> = {}): RunEvent => ({
  id,
  run_id: 7,
  ts: 1000 + id,
  step: 'board',
  kind: 'log',
  node: 'host',
  text: 'device',
  ...values,
})

export const state = (values: Partial<State> = {}): State => ({
  demo: false,
  can_pick: false,
  steps: STEPS,
  projects: [project()],
  runs: [],
  active: null,
  explain: null,
  links: null,
  tests: null,
  agent_problem: '',
  ...values,
})
