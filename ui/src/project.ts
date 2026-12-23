import { CORES, type Core, type Project } from './api'

/** Parts of the setup page, in the order in which a project is set up. */
export const SECTIONS = [
  { id: 'source', title: 'Source code' },
  { id: 'axf', title: 'AXF files' },
  { id: 'trace32', title: 'CMM scripts and TRACE32' },
  { id: 'files', title: 'Drivers and testers' },
  { id: 'recording', title: 'Recording' },
] as const
export type Section = (typeof SECTIONS)[number]['id']

/** Why this core cannot be recorded yet, or an empty text. */
export function coreLacks(project: Project, core: Core): string {
  const { image } = CORES.find((c) => c.id === core)!
  const { cmm, launch } = project.settings.cores[core]
  if (!project.axfs[image]) return `No ${image} AXF`
  if (!cmm) return 'No CMM script'
  if (project.cmm_problems[core]) return 'CMM script not found'
  return launch ? '' : 'No launch command'
}

/** Per section what is missing, or an empty text when it is complete enough to record at least one core. */
export function setupLacks(project: Project): Record<Section, string> {
  const withAxf = CORES.filter((c) => project.axfs[c.image])
  const has = (kind: string) => project.files.some((f) => f.kind === kind)
  return {
    source: project.sources ? '' : project.state === 'preparing' ? 'Source is being indexed' : 'Source could not be indexed',
    axf: withAxf.length ? '' : 'Add an AXF file',
    trace32: CORES.some(({ id }) => {
      const { cmm, launch } = project.settings.cores[id]
      return cmm && launch && !project.cmm_problems[id] && (!withAxf.length || withAxf.some((c) => c.id === id))
    }) ? '' : 'Set up TRACE32 for a core',
    files: has('driver') ? (has('tester') ? '' : 'Add a tester') : has('tester') ? 'Add a driver' : 'Add a driver and a tester',
    recording: '',
  }
}
