/** Shared stage registry, verified against backend events. */
// prettier-ignore
export const PARTS: Record<string, {title:string}> = {
  tester: { title: 'This PC' },
  host: { title: 'Android host' },
  device: { title: 'UFS device' },
  powertrace: { title: 'PowerTrace' },
  trace32: { title: 'TRACE32' },
  store: { title: 'Coverage store' },
  elf: { title: 'AXF analysis' },
  code: { title: 'Source search' },
  orchestrator: { title: 'Orchestrator' },
  coverage: { title: 'Coverage agent' },
  triage: { title: 'Triage agent' },
  summary: { title: 'Summary agent' },
  writer: { title: 'Test writer' },
  llm: { title: 'In-house LLM' },
  results: { title: 'Gap report' },
  reviewer: { title: 'Your review' },
}

// prettier-ignore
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
  coverage: { parts: ['store', 'elf', 'orchestrator', 'coverage', 'llm'], says: 'Validate trace integrity and merge coverage.', real: 'Checking that the recording can be trusted, then adding its lines to the coverage store.' },
  triage: { parts: ['store', 'code', 'orchestrator', 'triage', 'llm'], says: 'The triage agent reads the source around each gap to explain why no test reached it.' },
  review: { parts: ['orchestrator', 'summary', 'llm', 'results', 'reviewer'], says: 'The summary agent puts the calculated result into words. Uncertain gaps wait for a person.' },
}
