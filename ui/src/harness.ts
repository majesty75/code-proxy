import type { IconName } from './Icon'

export interface Part { title: string; hint: string; icon: IconName; about: string; later?: boolean }

/** Every part of the harness. The ids match the log lines. */
export const PARTS: Record<string, Part> = {
  tester: { title: 'This PC', hint: 'Controls the board', icon: 'pc', about: 'Sends the driver, the tester and the test command to the board over ADB.' },
  host: { title: 'Android host', hint: 'Runs the tester', icon: 'board', about: 'Loads the driver and runs UfsTester, which sends commands to the UFS device.' },
  device: { title: 'UFS device', hint: 'Runs firmware', icon: 'cores', about: 'The device under test. One core is recorded in each run.' },
  powertrace: { title: 'PowerTrace', hint: 'Captures ETM', icon: 'wave', about: 'Captures the ETM trace of the selected core while the test runs.' },
  trace32: { title: 'TRACE32', hint: 'Attaches, decodes', icon: 'window', about: 'Runs your CMM script, checks the trace, decodes the recording and exports the coverage.' },
  store: { title: 'Coverage store', hint: 'Lines hit in every run', icon: 'store', about: 'Keeps which lines each run executed and adds them up over all runs.' },
  elf: { title: 'AXF analysis', hint: 'Addresses to lines', icon: 'match', about: 'Knows which source lines have code, and at which addresses.' },
  code: { title: 'Source search', hint: 'Read only', icon: 'search', about: 'Finds functions and declarations in the firmware source for the agents.' },
  orchestrator: { title: 'Orchestrator', hint: 'Decides what happens next', icon: 'branch', about: 'Takes over after the export. Calls the other agents and writes the run report.' },
  coverage: { title: 'Coverage agent', hint: 'Can we trust it?', icon: 'shield', about: 'Checks whether hits and misses can be trusted, then lists the gaps to explain.' },
  triage: { title: 'Triage agent', hint: 'Why was it missed?', icon: 'agent', about: 'Reads the source around one gap at a time and explains why no test reached it.' },
  writer: { title: 'Test writer', hint: 'Phase 2', icon: 'pencil', about: 'Will write tests for confirmed gaps.', later: true },
  llm: { title: 'In-house LLM', hint: 'Through OpenCode', icon: 'server', about: 'The model behind every agent. Nothing leaves the company network.' },
  results: { title: 'Gap report', hint: 'Every gap with evidence', icon: 'report', about: 'The result of the run: each gap with its category, evidence and confidence.' },
  reviewer: { title: 'Your review', hint: 'Confirm uncertain gaps', icon: 'person', about: 'Gaps the agent is not sure about wait here for a person.' },
}

export const PHASE_ICONS: Record<string, IconName> = {
  Board: 'board', 'Trace check': 'wave', Recording: 'record', Coverage: 'store', Triage: 'agent', Report: 'report',
}

/** Parts that a real run does not reach yet. Only the simulation shows them at work. */
export const NOT_CONNECTED = ['orchestrator', 'coverage', 'triage', 'llm', 'results', 'reviewer']
export const PHASES_NOT_CONNECTED = ['Triage', 'Report']

/** Which parts work during each step, and what happens in one sentence. real: where a real run differs. */
export const STEPS: Record<string, { parts: string[]; says: string; real?: string }> = {
  board: { parts: ['tester', 'host'], says: 'Checking that the selected ADB device answers.' },
  push: { parts: ['tester', 'host'], says: 'Copying the driver and tester to /data, replacing any old copy.' },
  driver: { parts: ['tester', 'host'], says: 'Removing the loaded driver and loading the selected one.' },
  chmod: { parts: ['tester', 'host'], says: 'Making sure the tester can be executed.' },
  tl_init: { parts: ['tester', 'host', 'device'], says: 'Initialising the device. The output must contain PASSED.' },
  trace32: { parts: ['trace32'], says: 'Closing old TRACE32 processes and starting a new one.' },
  cmm: { parts: ['trace32', 'powertrace', 'device'], says: 'Running your CMM script from its own folder to attach to core {core} and set up ETM.' },
  arm: { parts: ['trace32', 'powertrace'], says: 'Arming the trace.' },
  burst: { parts: ['device', 'powertrace', 'trace32'], says: 'Recording core {core} for 1 second to prove the trace is clean before the real test.' },
  record: { parts: ['tester', 'host', 'device', 'powertrace', 'trace32'], says: 'The test runs on the board while PowerTrace records core {core}.' },
  export: { parts: ['trace32', 'store'], says: 'TRACE32 decodes the recording and writes line coverage to a file.' },
  coverage: { parts: ['store', 'elf', 'orchestrator', 'coverage', 'llm'], says: 'The coverage agent checks that the result can be trusted, then lists the gaps.', real: 'Checking that the recording can be trusted, then adding its lines to the coverage store.' },
  triage: { parts: ['store', 'code', 'orchestrator', 'triage', 'llm'], says: 'The triage agent reads the source around each gap to explain why no test reached it.' },
  review: { parts: ['results', 'reviewer'], says: 'Saving the gap report. Uncertain gaps wait for a person.' },
}
