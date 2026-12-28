import type { Core, ProposalKind, ProposalResult, Settings, TestProposal } from '../../lib/api'

export const KINDS: Record<ProposalKind, string> = {
  command: 'Existing test',
  new_test: 'Needs a new test',
  tester_feature: 'Needs a tester feature',
  none: 'No host test',
}
export const RESULTS: Record<ProposalResult, { text: string; tone: '' | 'ok' | 'warn' | 'bad' }> = {
  recording: { text: 'Recording', tone: '' },
  simulated: { text: 'Simulated only', tone: 'warn' },
  failed: { text: 'Recording failed', tone: 'bad' },
  unproven: { text: 'Not proven', tone: 'warn' },
  missed: { text: 'Not reached', tone: 'bad' },
  partly: { text: 'Partly reached', tone: 'warn' },
  test_failed: { text: 'Reached, test failed', tone: 'bad' },
  reached: { text: 'Reached once', tone: 'ok' },
  confirmed: { text: 'Reached twice', tone: 'ok' },
}

/** What a proposal waits for, or how it ended. */
export function status(p: TestProposal): { text: string; tone: string } {
  if (p.state === 'rejected') return { text: 'Rejected', tone: '' }
  if (p.kind !== 'command') return { text: KINDS[p.kind], tone: 'warn' }
  if (p.result) return RESULTS[p.result]
  return p.state === 'approved' ? { text: 'To record', tone: '' } : { text: 'To review', tone: 'warn' }
}

/** Can another test be proposed after this one? The server decides the same way. */
export const over = (p: TestProposal) =>
  p.state === 'rejected' || ['missed', 'partly', 'failed'].includes(p.result)

/** What a person has to do next, in words. Empty when nothing is left. */
export function nextStep(p: TestProposal): string {
  if (p.state === 'rejected') return ''
  if (p.kind !== 'command')
    return 'The harness cannot do this. Give it to the person who maintains the tester.'
  if (p.state === 'proposed') return 'Read the command and the evidence, then approve or reject it.'
  if (!p.result) return 'Record it. The recording shows whether the lines run.'
  return {
    recording: 'The test runs now.',
    simulated: 'A simulated run proves nothing. Record it on the board.',
    failed: 'The run ended without coverage. Record it again.',
    unproven: 'The recording was not complete, so it proves no miss. Record it again.',
    missed: 'The command does not reach the lines. Propose another test.',
    partly:
      'The lines that are left are a new gap. Give it a reason in Gap review, then propose a test for it.',
    test_failed: 'The lines ran, but the test failed. This can be an error in the firmware. Look at the run.',
    reached: 'Record it once more to confirm it.',
    confirmed: '',
  }[p.result]
}

/** The cores whose recordings count for a view: the core itself, or all that share the image. */
export const coresOf = ({ cores, images }: Settings, view: string): Core[] =>
  Object.hasOwn(cores, view) ? [view] : Object.keys(cores).filter((core) => images[core] === view)

export const lines = (numbers: number[]) => (numbers.length > 1 ? 'Lines ' : 'Line ') + numbers.join(', ')

/** The newest proposal for a gap. A gap that was partly reached has another ID, but shares its lines. */
export const proposalFor = (
  all: TestProposal[],
  gap: { module: string; function: string; entry: number; lines: number[] },
) =>
  all.find(
    ({ target: t }) =>
      t.module === gap.module &&
      t.function === gap.function &&
      t.entry === gap.entry &&
      t.lines.some((line) => gap.lines.includes(line)),
  )
