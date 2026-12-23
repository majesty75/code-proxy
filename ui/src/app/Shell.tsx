import { useEffect, useState, type ReactNode } from 'react'
import { Activity, Check, Layers, LoaderCircle, Moon, PanelLeft, Search, Sun, X } from 'lucide-react'
import { Badge, Button, Dialog, IconButton } from '../components/ui'
import { failed } from '../features/runs/metrics'
import type { Project, Run, State } from '../lib/api'
import { shortCommand, started } from '../lib/run'
import { navigate, pages, sections, type Navigate, type Page } from './navigation'

const WIDE = 900 // From this width on, the sidebar starts open.
const OVERLAY = 750 // Up to this width it covers the page. The same as in workbench.css.

type Props = {
  state: State
  project?: Project
  runs: Run[]
  go: Navigate
  page?: Page
  online: boolean
  review: number
  children: ReactNode
}
export function Shell({ state, project, runs, go, page, online, review, children }: Props) {
  const [dark, setDark] = useState(() => localStorage.getItem('theme') !== 'light')
  const [collapsed, collapse] = useState(() => innerWidth < WIDE)
  const [query, search] = useState<string | null>(null)
  useEffect(() => {
    const theme = dark ? 'dark' : 'light'
    document.documentElement.dataset.theme = theme
    localStorage.setItem('theme', theme)
  }, [dark])
  useEffect(() => {
    let wide = innerWidth >= WIDE
    function resized() {
      if (innerWidth >= WIDE === wide) return
      wide = !wide
      collapse(!wide)
    }
    function moved() {
      if (innerWidth <= OVERLAY) collapse(true)
    }
    window.addEventListener('resize', resized)
    window.addEventListener('hashchange', moved)
    return () => {
      window.removeEventListener('resize', resized)
      window.removeEventListener('hashchange', moved)
    }
  }, [])
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        search('')
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [])
  const selected = typeof page === 'number' ? 'history' : page
  const active = state.runs.find((r) => r.id === state.active)
  const results =
    query === null
      ? []
      : [
          ...state.projects.map((p) => ({
            label: p.name,
            open: () => navigate({ project: p.id, page: 'summary' }),
          })),
          ...(project ? pages.map((key) => ({ label: sections[key].label, open: () => go(key) })) : []),
          ...runs.map((r) => ({ label: '#' + r.id + ' · ' + r.inputs.command, open: () => go(r.id) })),
        ]
          .filter((r) => r.label.toLowerCase().includes(query?.toLowerCase() ?? ''))
          .slice(0, 12)
  return (
    <div className={'workbench ' + (collapsed ? 'collapsed' : '')}>
      <header className="top">
        <div className="logo">
          <button className="row" onClick={() => navigate(null)}>
            <i />
            Harness
          </button>
          <IconButton label="Toggle sidebar" onClick={() => collapse(!collapsed)}>
            <PanelLeft />
          </IconButton>
        </div>
        {project && (
          <>
            <select
              className="switch"
              aria-label="Switch project"
              value={project.id}
              onChange={(e) => navigate({ project: Number(e.target.value), page: 'summary' })}
            >
              {state.projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <span className="crumb">
              /　{selected && sections[selected].label}
              {typeof page === 'number' && '　/　#' + page}
            </span>
          </>
        )}
        <div className="grow" />
        {active?.project_id && active.id !== page && (
          <Button variant="link" onClick={() => navigate({ project: active.project_id!, page: active.id })}>
            Run #{active.id} active
          </Button>
        )}
        {state.demo && <Badge tone="warn">Simulated</Badge>}
        <Button className="search" aria-label="Search or jump" onClick={() => search('')}>
          <Search />
          <span>Search or jump to…</span>
          <kbd>{/Mac/.test(navigator.userAgent) ? '⌘' : 'Ctrl'} K</kbd>
        </Button>
        <div className="themes">
          {[false, true].map((value) => (
            <IconButton
              key={String(value)}
              label={value ? 'Dark mode' : 'Light mode'}
              aria-pressed={value === dark}
              onClick={() => setDark(value)}
            >
              {value ? <Moon /> : <Sun />}
            </IconButton>
          ))}
        </div>
      </header>
      {!collapsed && (
        <aside>
          <nav aria-label="Workspace">
            <button aria-current={!project ? 'page' : undefined} onClick={() => navigate(null)}>
              <Layers />
              Projects
            </button>
          </nav>
          {project && (
            <>
              <nav aria-label="Project">
                {pages.map((key) => {
                  const { icon: Icon, label } = sections[key]
                  return (
                    <button
                      key={key}
                      aria-current={selected === key ? 'page' : undefined}
                      onClick={() => go(key)}
                    >
                      <Icon />
                      {label}
                      {key === 'review' && review > 0 && <small>{review}</small>}
                    </button>
                  )
                })}
              </nav>
              <div className="recent">
                <small>Recent runs</small>
                {runs.slice(0, 8).map((r) => (
                  <button
                    key={r.id}
                    title={r.inputs.command}
                    aria-current={r.id === page ? 'page' : undefined}
                    onClick={() => go(r.id)}
                  >
                    <span className={failed(r) ? 'bad' : r.status}>
                      {r.status === 'running' ? (
                        <LoaderCircle />
                      ) : r.status === 'done' && !failed(r) ? (
                        <Check />
                      ) : (
                        <X />
                      )}
                    </span>
                    <span className="ellipsis">
                      {shortCommand(r.inputs.command)}
                      <small className="ellipsis">
                        #{r.id}　·　{r.inputs.core}　·　{started(r.created)}
                      </small>
                    </span>
                  </button>
                ))}
              </div>
            </>
          )}
          <footer>
            <Activity className={online ? 'ok' : 'bad'} />
            Harness {online ? 'online' : 'offline'}
          </footer>
        </aside>
      )}
      {children}
      {query !== null && (
        <Dialog title="Jump to" close={() => search(null)}>
          <div className="stack">
            <input
              // Otherwise the dialog focuses its close button.
              // oxlint-disable-next-line jsx-a11y/no-autofocus
              autoFocus
              aria-label="Search"
              value={query}
              placeholder="Enter project, page or run"
              onChange={(e) => search(e.target.value)}
            />
            {results.map((r, i) => (
              <Button
                className="jump"
                variant="ghost"
                key={i}
                onClick={() => {
                  search(null)
                  r.open()
                }}
              >
                <span className="ellipsis">{r.label}</span>
              </Button>
            ))}
            {!results.length && <p>No matches</p>}
          </div>
        </Dialog>
      )}
    </div>
  )
}
