const PATHS = {
  pc: 'M4 5h16v10H4zM2 19h20',
  board: 'M7 2.5h10a1.5 1.5 0 0 1 1.5 1.5v16a1.5 1.5 0 0 1-1.5 1.5H7A1.5 1.5 0 0 1 5.5 20V4A1.5 1.5 0 0 1 7 2.5zM10.5 18.5h3',
  cores: 'M6 6h12v12H6zM12 6v12M6 12h12M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3',
  wave: 'M2 12h4l2.5-7 4 14 3-10 1.5 3h5',
  window: 'M3 4.5h18v15H3zM3 8.5h18M7 12l2.5 2L7 16M12 16h4',
  record: 'M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18zM12 9a3 3 0 1 0 0 6a3 3 0 0 0 0-6z',
  match: 'M4 6h6M4 12h6M4 18h6M14 6h6M14 12h6M14 18h6M10 6l4 6M10 12l4-6M10 18h4',
  store: 'M4 6c0-4 16-4 16 0v12c0 4-16 4-16 0zM4 6c0 4 16 4 16 0M4 12c0 4 16 4 16 0',
  agent: 'M12 3l2 6.5L20.5 12L14 14.5L12 21l-2-6.5L3.5 12L10 9.5zM19 3v4M17 5h4',
  search: 'M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 0 0 0-13zM15.5 15.5L21 21',
  report: 'M6 2.5h8.5L19 7v14.5H6zM14 2.5V7.5h5M9.5 12h6M9.5 16h6',
  person: 'M12 4a4 4 0 1 0 0 8a4 4 0 0 0 0-8zM4.5 20.5c0-7 15-7 15 0',
  branch: 'M12 3a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5zM5.5 16a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5zM18.5 16a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5zM12 8v4M5.5 16v-4h13v4',
  shield: 'M12 3l7.5 2.5v6c0 5-3.5 8-7.5 9.5c-4-1.5-7.5-4.5-7.5-9.5v-6zM8.5 12l2.5 2.5l4.5-5',
  pencil: 'M4 20l1-4.5L16.5 4L20 7.5L8.5 19zM14 6.5L17.5 10',
  server: 'M4 4h16v7H4zM4 13h16v7H4zM7.5 7.5h.01M7.5 16.5h.01M11 7.5h5M11 16.5h5',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  cross: 'M7 7l10 10M17 7L7 17',
  back: 'M15 5.5L8.5 12l6.5 6.5',
  next: 'M9 5.5l6.5 6.5L9 18.5',
  plus: 'M12 5v14M5 12h14',
  sliders: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5zM9 14.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5z',
  sidebar: 'M3 4.5h18v15H3zM9 4.5v15',
}
export type IconName = keyof typeof PATHS

export const Icon = ({ name, size = 20 }: { name: IconName; size?: number }) => (
  <svg className="svg-icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[name]} /></svg>
)
