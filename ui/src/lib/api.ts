export type Core = string
export type Image = string
export type Kind = 'driver' | 'tester' | 'axf'
export type Scores = [number, number, number, number]
export type Receipt = {
  input: number
  output: number
  cached: number
  attempts: number
  reported: number
  partial: boolean
}
export type Area = { place: string; level: 'high' | 'low' }
export type Triage = {
  model: string
  minutes: number
  automatic: boolean
  limit: number
  /** Gaps that are explained at the same time. */
  parallel: number
  /** How much files and folders matter. The first one that fits counts. */
  areas: Area[]
  /** Files and folders that triage leaves out, and the lines that a gap needs at least. */
  skip: string[]
  smallest: number
  weights: Scores
  ratings: Record<Chosen, Scores>
  allowed: Chosen[]
}
/** The agents that use a model. */
export type Agent = 'triage' | 'summary' | 'links' | 'tests'
export type AgentUsage = Partial<Record<Agent, Receipt>>
export type Stage = 'prepare' | 'investigate' | 'review' | 'retry'
export type Minutes = { manual: number | null; assisted: number | null }
/** Active minutes per reviewed gap. The server adds up the stages. */
export type Baseline = Minutes & { stages: Partial<Record<Stage, Minutes>> }
/** Price of one million tokens. */
export type Rates = {
  currency: string
  input: number | null
  cached: number | null
  output: number | null
}
/** Counts behind every ratio of the impact page. Null means that nothing was measured. */
type Operations = {
  captures: { clean: number; attempts: number }
  closures: { closed: number; verified: number; critical: number }
  board: { lines: number; hours: number; runs: number }
  repeat: { confirmed: number; reached: number }
  exclusions: { contradicted: number; decided: number }
  diagnosis: { median_minutes: number | null; runs: number }
  cost: { currency: string; total: number | null; per_gap: number | null; partial: boolean }
}
/** Results of the tests of the harness itself, recorded when it was built. */
export type Checks = {
  recorded: number
  python: string
  system: string
  commit: string
  /** The working folder differed from the commit. */
  modified: boolean
  suites: Suite[]
}
export type Suite = {
  name: string
  area: 'backend' | 'frontend'
  seconds: number
  tests: { name: string; state: 'passed' | 'failed' | 'skipped' }[]
}
export type Insights = {
  reached: number
  total: number
  missing: string[]
  review: number
  open: number
  trend: { id: number; run_id: number | null; core: string; new: number; reached: number; name: string }[]
  usage: Receipt
  agents: AgentUsage
  operations: Operations
  quality: {
    accepted: number
    rejected: number
    pending: number
    reviewed: number
    by_run: Record<number, number>
    confidence: Record<string, number>
  }
}
export const STATUS: Record<Run['status'], string> = {
  running: 'Running',
  done: 'Finished',
  failed: 'Failed',
  stopped: 'Stopped',
  interrupted: 'Interrupted',
}

export interface Step {
  id: string
  phase: string
  title: string
}
export interface Inputs {
  command: string
  core: Core
  driver: number | null
  tester: number | null
  /** Serial of the ADB device, or empty. */
  device: string
  /** The approved test proposal that this run tries. */
  proposal?: number
}
/** What a run used. Runs from an older version lack some of it. */
interface Used {
  /** Of an imported run: its name. */
  command: string
  /** Recorded without the harness. Only its coverage is known. */
  imported?: boolean
  /** Name of the imported file. */
  file?: string
  /** When TRACE32 wrote it, in seconds. */
  recorded?: number | null
  core: Core
  picked?: Pick<Inputs, 'driver' | 'tester'> & Partial<Pick<Inputs, 'device'>>
  driver?: string
  tester?: string
  device?: string
  axf?: string
  source_root?: string
  cmm?: string
  proposal?: number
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
/** A gap that a run reached (R) or that is still open (G). */
export interface EvidenceRow {
  id: string
  kind: 'reached' | 'open'
  gap: string
  module: string
  function: string
  entry: number
  file: string
  lines: number[]
  category: Chosen | 'OPEN'
  /** Null while nobody has explained the gap. */
  importance: number | null
  confidence: Finding['confidence']
  to_review: boolean
  text: string
  /** Only for reached gaps: did all of its lines run? */
  closed?: boolean
  next?: string
}
/** Totals since the recording was armed. */
export interface Sample {
  t: number
  records: number
  passed: number
  failed: number
}
/** Incremental observations. Demo results carry the simulated flag on the run.
 * Runs from an older version lack some of it. */
export interface Result {
  summary?: { outcome: string; change: string; risk: string; next: string; evidence?: EvidenceRow[] }
  /** The summary in the words of the summary agent. */
  narrative?: {
    headline: string
    findings: { evidence: string; text: string }[]
    risk: string
    next: string
    model: string
  }
  /** Why there is no narrative, or empty. */
  narrative_note?: string
  usage?: Receipt
  agents?: AgentUsage
  closures?: { closed: number; partly: number; critical: number; contradicted: number }
  gaps?: {
    total: number
    unexplained: number
    to_review: number
    categories: { category: Chosen | 'OPEN'; gaps: number; lines: number; importance: number | null }[]
  }
  samples?: Sample[]
  /** How long the run needed the board and TRACE32. */
  board_seconds?: number
  triage?: { state: string; message: string; done: number; total: number }
  limits?: string[]
  folder?: string
  files?: { name: string; size: number }[]
  burst?: {
    records: number
    flow_errors?: number
    fifo_overflows?: number
    source_checked?: number
    source_seen?: number
  }
  /** What TRACE32 does right now. Null once the run no longer uses it. */
  powerview?: PowerView | null
  /** When the test will be stopped, in seconds. Only set while it runs. */
  deadline?: number | null
  records?: number
  test?: {
    ended: 'finished' | 'stopped' | 'timeout' | 'lost'
    exit_code: number | null
    passed: number
    failed: number
  }
  trace?: { flow_errors: number | null; fifo_overflows: number | null }
  verdict?: 'accept' | 'hits_only' | 'quarantine'
  /** before, after and total: lines of this core, around this run. */
  coverage?: {
    id: number | null
    hits: number
    new: number
    before?: number
    after?: number
    total?: number
  }
}
export interface PowerView {
  /** ready, script and waiting: it answers. busy, stuck and dialog: it does not.
   * waiting: a script waits for a person. stuck: it also does no work. dialog: a message box blocks it. */
  state: 'ready' | 'script' | 'waiting' | 'busy' | 'stuck' | 'dialog'
  /** The command, or the script. */
  doing?: string
  /** When that began, in seconds. */
  since?: number
  /** The message, or the place in the script. */
  text?: string
  /** The last line that the script printed. */
  output?: string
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
  check_fifo: boolean
  /** model: provider/model, or empty for the one OpenCode uses by itself. minutes: per gap. */
  triage: Triage
  images: Record<string, string>
  descriptions: Record<string, string>
  summary: { enabled: boolean; minutes: number }
  /** macro: what registers a test in the tester source, or empty. minutes: for one proposal.
   * tries: proposals for the same lines. */
  tests: { macro: string; minutes: number; tries: number }
  baseline: Baseline
  rates: Rates
}
export interface StoredFile {
  id: number
  kind: Kind
  name: string
  label: string
  size: number
  sha256: string
  added: number
}
interface AxfStats {
  sizes: { code: number; read_only: number; read_write: number; zero_init: number }
  code_regions: { name: string }[]
  overlays: { start: number; end: number; regions: string[] }[]
  functions: number
  compile_units: number
  compilers: string[]
  source_lines: number
}
/** What the index of a source folder holds. */
interface Indexed {
  files: number
  functions: number
  chunks: number
  skipped: string[]
}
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
  maps: Partial<Record<Image, CodeMap>>
}
export interface State {
  demo: boolean
  can_pick: boolean
  steps: Step[]
  /** Newest first, as are the runs. */
  projects: Project[]
  runs: Run[]
  active: number | null
  explain: Job | null
  links: LinkJob | null
  tests: TestJob | null
  /** Why the agents cannot run on this PC, or empty. */
  agent_problem: string
}
/** Gaps that the triage agent explains, some of them at the same time. */
export interface Job {
  usage: Receipt
  run_id: number | null
  id: number
  project_id: number
  view: View
  /** login: OpenCode has no valid login. */
  state: 'running' | 'done' | 'stopped' | 'failed' | 'login'
  message: string
  gaps: {
    id: string
    module: string
    function: string
    lines: number
    state: 'waiting' | 'running' | 'done' | 'skipped' | 'failed'
    text: string
    /** What the agent does right now, or empty. */
    doing: string
    /** How many AgentStep there are. They are read on their own, because they can be long. */
    steps: number
  }[]
}
/** What the triage agent thought, wrote or did for one gap. problem: an attempt that failed. */
export interface AgentStep {
  at: number
  kind: 'thought' | 'text' | 'tool' | 'problem'
  /** For a tool its name. */
  text: string
  /** Only for a tool, as JSON. The answer is plain text when the call was refused. */
  arguments?: string
  answer?: string
  refused?: boolean
}
/** problem says why a device, or adb itself, cannot be used. */
export interface Devices {
  devices: { serial: string; model: string; problem: string }[]
  problem: string
}
export interface Problem {
  field: 'axf' | 'driver' | 'tester' | 'device' | 'trace32' | 'command'
  text: string
}
/** Lines that match a pattern. total can be more than there are matches. */
export interface Matches {
  matches: { file: string; line: number; function: string; text: string }[]
  total: number
  files: number
}
/** How two pieces of code are connected, and how sure that is. */
export interface CodeLink {
  function?: string
  where?: string
  in?: string
  how?: string
  proof?: 'binary' | 'rule' | 'possible' | 'source only'
  state?: string
  line_state?: string
  file?: string
  line?: number
  text?: string
  /** What a call through a pointer can lead to. */
  may_reach?: string[]
}
/** A value that selects a function, by a confirmed rule. */
export interface Selection {
  value: string
  function: string
  rule: string
  /** Where the source sends the value, or in words why there is no place. */
  sent: string[] | string
  file: string
  line: number
}
export interface CodeFunction {
  name: string
  note?: string
  /** Several functions have this name. */
  choose?: { name: string; file: string; first: number; last: number }[]
  file?: string
  first?: number
  source?: string
  state?: string
  built_in?: Record<Image, string>
  selected_by?: Selection[]
  callers?: CodeLink[]
  referenced_by?: CodeLink[]
  calls?: CodeLink[]
  calls_through_pointers?: CodeLink[]
}
type UseKind = 'write' | 'address' | 'call' | 'read' | 'condition' | 'list'
export interface CodeSymbol extends Partial<Record<UseKind, CodeLink[]>> {
  name: string
  definitions: { kind: string; file: string; first: number; text: string }[]
  selects?: Selection[]
  active_values?: string | { image: Image; value: string; compiled_files: number }[]
}
/** What the harness read from an AXF about its calls. */
export interface CodeMap {
  problem?: string
  functions?: number
  calls?: number
  indirect?: number
  addresses?: number
  macros?: number
  missing?: string[]
}
/** Functions without a known way in. */
export interface MapCheck {
  /** false: checked are all functions of the AXF, and otherwise those that ran. */
  recorded: boolean
  checked: number
  /** Only a pointer or a rule leads to these. */
  indirect: number
  unexplained: CodeLink[]
}
/** An agent that works outside of a run. */
interface AgentJob {
  id: number
  project_id: number
  state: 'running' | 'done' | 'failed' | 'stopped'
  message: string
  doing: string
  usage: Receipt
}
/** The link agent looks for rules. */
export type LinkJob = AgentJob
/** The test writer proposes a test for one gap. */
/** loop: null when the agent only proposes. run: the recording of this try. filled: every line of the gap ran. */
export type TestJob = AgentJob & {
  view: View
  gap: string
  loop: { try: number; tries: number; run: number | null; filled: boolean } | null
}
export type ProposalKind = 'command' | 'new_test' | 'tester_feature' | 'none'
/** What one recording says about the lines of a proposal. unproven: not complete, so it proves no miss. */
type Outcome = 'recording' | 'simulated' | 'failed' | 'unproven' | 'missed' | 'partly' | 'reached'
/** The best of all recordings. confirmed: reached twice with a passed test. */
export type ProposalResult = Outcome | 'test_failed' | 'confirmed'
export interface TestProposal {
  id: number
  view: View
  /** The ID that the gap had. It changes when some of its lines are reached. */
  gap: string
  target: { module: string; function: string; entry: number; file: string; lines: number[] }
  kind: ProposalKind
  /** Empty unless kind is command. */
  command: string
  state: 'proposed' | 'approved' | 'rejected'
  /** Who approved or rejected it. */
  decided_by: 'person' | 'loop' | ''
  created: number
  detail: {
    why: string
    needs: string
    warnings: string[]
    evidence: { claim: string; type: string; ref: string }[]
    reason: { category: Chosen; summary: string }
    /** The job of the loop that asked for it, or null. */
    loop: number | null
  }
  /** Newest first. */
  recordings: { id: number; outcome: Outcome; reached: number[]; test_failed: boolean }[]
  /** Empty before the first recording. */
  result: ProposalResult | ''
}
/** Accepted gaps without an open proposal, the most important first. */
export interface Targets {
  total: number
  /** Gaps that a test could help with, once a person accepts their reason. */
  to_review: number
  rows: (TestProposal['target'] & {
    gap: string
    view: View
    area: Area['level'] | ''
    category: Chosen
    summary: string
    importance: number
  })[]
}
/** A test of the tester, read from its source. */
export interface TestCase {
  name: string
  short: string
  category: string
  /** file:line of the macro. */
  registered: string
  /** Of the function, or empty when it was not found. */
  file: string
  line: number
  parameters: string[]
  parameters_complete: boolean
}
export type RuleState = 'proposed' | 'confirmed' | 'rejected'
export interface LinkExample {
  /** Empty when the value comes from outside the firmware. */
  function: string
  target: string
  via: string
  file: string
  line: number
}
/** How the firmware reaches functions without a direct call. */
export interface LinkRule {
  id: number
  state: RuleState
  reason: string
  rule: {
    kind: 'register' | 'wrapper' | 'dispatch'
    title: string
    function: string
    argument: number
    pointer: string
    sender: string
    field: string
    table: string
    enum: string
    receiver: string
  }
  detail: {
    links: number
    functions: number
    explains: string[]
    evidence: string
    examples: LinkExample[]
  }
}
export interface LinksView {
  /** null: the source is not indexed. */
  figures: { pointer_calls: number; with_target: number } | null
  rules: LinkRule[]
}
export interface Hit {
  file: string
  kind: string
  name: string
  first: number
  last: number
  text: string
}

type LineState = 'hit' | 'partial' | 'missed' | 'unknown'
type Counts = Record<LineState, number>
/** A core or an image shared by several cores. */
type View = string
/** ways: directions of all conditional branches, two for each. */
export interface Numbers extends Counts {
  ways: number
  ways_seen: number
  /** Lines that did not run, per category or status. */
  causes: Partial<Record<Cause, number>>
  gaps: number
  /** Gaps without a reason. */
  open_gaps: number
  /** Gaps whose explanation waits for a person. */
  to_review: number
}
/** Categories. The triage agent gives a gap one of these, and a person can overrule it. */
export type Chosen =
  | 'BACKGROUND_IDLE'
  | 'INIT_BOOT'
  | 'CONFIG_DISABLED'
  | 'EMULATOR_ONLY'
  | 'DEAD_CODE'
  | 'FAULT_INJECTION'
  | 'LOAD_PERFORMANCE'
  | 'TEST_HARNESS_ONLY'
  | 'DEBUG'
  | 'UNATTRIBUTABLE'
  | 'UNIT_TEST_COVERED'
  | 'TRACE_QUALITY'
  | 'GENUINE_TEST_GAP'
/** OPEN is missed and not triaged yet. NOT_MEASURED is unknown, because no recording proves a miss. */
export type Cause = Chosen | 'OPEN' | 'NOT_MEASURED'
export interface Finding {
  id: number
  category: Chosen
  summary: string
  /** Empty when a person chose the category. */
  confidence: '' | 'high' | 'medium' | 'low'
  author: 'agent' | 'person'
  review: '' | 'accepted' | 'rejected'
  to_review: boolean
  created: number
  detail: {
    controlling_condition?: { file: string; line: number; text: string }
    evidence?: { claim: string; type: string; ref: string }[]
    alternatives?: { category: Chosen; why_less_likely?: string }[]
    missing_evidence?: string[]
    next_step?: string
  }
}
/** Neighbouring missed lines of a function. */
export interface Gap {
  id: string
  lines: number[]
  whole: boolean
  finding: Finding | null
}
/** Why triage leaves out a gap. elsewhere: not next to what the chosen run executed. */
export type LeftOut = 'follows' | 'no_way' | 'no_map' | 'no_source' | 'skipped' | 'small' | 'elsewhere'
/** total = explained + rejected + viable + all of left_out. */
export interface Scope {
  total: number
  explained: number
  /** Gaps whose answer a person rejected. */
  rejected: number
  viable: number
  left_out: Partial<Record<LeftOut, number>>
}
/** The files and functions that have gaps. */
export interface GapPlaces {
  files: { file: string; gaps: number }[]
  functions: { module: string; function: string; entry: number; gaps: number }[]
}
export interface CoverageSummary extends Numbers {
  /** Per core in view: was any recording of it complete? */
  cores: Partial<Record<Core, 'complete' | 'partial' | 'none'>>
  /** Why lines are unknown. */
  why: { overlay: number; recording: number; no_state: number }
  /** Newest first. */
  runs: Recording[]
}
interface Recording {
  run_id: number | null
  id: number
  core: Core
  name: string
  added: number
  complete: boolean
  /** Lines that ran, and those that ran in no earlier recording. */
  hits: number
  new: number
  /** Branch directions that no earlier recording had seen. */
  new_ways: number
  /** Lines that ran in no other recording. */
  only: number
  /** False when the earlier recordings had seen all of it. */
  adds: boolean
}
/** A recording that reached a function, and how many of its lines. */
export interface Reached {
  id: number
  name: string
  core: Core
  lines: number
  only: number
}
export interface ModuleRow extends Numbers {
  name: string
  functions: number
}
export interface FunctionRow extends Numbers {
  name: string
  entry: number
}
/** Consecutive source lines of a function. Lines without code have no state. */
export interface FunctionPart {
  file: string
  path: string
  /** False for code inlined from another file. */
  own: boolean
  changed: boolean
  gaps: Gap[]
  lines: {
    line: number
    text: string
    state?: LineState
    gap?: string
    cause?: Cause | ''
    runs?: number[]
  }[]
}

async function request<T>(method: string, path: string, body?: BodyInit, headers?: HeadersInit): Promise<T> {
  const response = await fetch(`/api/${path}`, { method, body, headers })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    if (Array.isArray(data?.detail))
      throw new Error(data.detail.map((issue: { msg: string }) => issue.msg).join('. '))
    throw new Error(
      typeof data?.detail === 'string' ? data.detail : `The harness answered with error ${response.status}`,
    )
  }
  return data
}

export const api = <T>(method: string, path: string, body?: unknown) =>
  body === undefined
    ? request<T>(method, path)
    : request<T>(method, path, JSON.stringify(body), { 'Content-Type': 'application/json' })

/** image: which AXF of the project it is. */
export const upload = (project: number, kind: Kind, file: File, image?: Image) =>
  request<StoredFile>(
    'POST',
    `projects/${project}/files?${new URLSearchParams({ kind, name: file.name, ...(image && { image }) })}`,
    file,
  )

export const importRun = (
  project: number,
  about: { core: Core; name: string; file: string; complete: boolean },
  file: File,
) =>
  request<{ id: number }>(
    'POST',
    `projects/${project}/runs/import?${new URLSearchParams({ ...about, complete: String(about.complete) })}`,
    file,
  )
