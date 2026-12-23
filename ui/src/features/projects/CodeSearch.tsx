import { useState } from 'react'
import { Button, Notice, Panel, Table } from '../../components/ui'
import {
  api,
  type CodeFunction,
  type CodeLink,
  type CodeSymbol,
  type Hit,
  type Matches,
  type Project,
  type Selection,
} from '../../lib/api'
import { useAction } from '../../lib/async'

const tools = {
  search: 'Words',
  grep: 'Pattern',
  function: 'Function',
  symbol: 'Variable, macro or type',
} as const
type Tool = keyof typeof tools
type Answer =
  | { tool: 'search'; found: Hit[] }
  | { tool: 'grep'; found: Matches }
  | { tool: 'function'; found: CodeFunction }
  | { tool: 'symbol'; found: CodeSymbol }

/** The questions that the triage agent can ask about the code. */
export function CodeSearch({ project }: { project: Project }) {
  const images = Object.keys(project.axfs)
  const [tool, choose] = useState<Tool>('search')
  const [q, set] = useState('')
  const [code, setCode] = useState('firmware')
  const [image, setImage] = useState(images[0] ?? '')
  const [answer, show] = useState<Answer>()
  const { execute, error, pending } = useAction()
  const exact = tool === 'function' || tool === 'symbol'
  const ask = (values: Record<string, string>) =>
    execute(async () => {
      show(undefined)
      const query = new URLSearchParams({ ...values, ...(exact ? { image } : { code }) })
      const found = await api<Answer['found']>('GET', `projects/${project.id}/code/${tool}?${query}`)
      show({ tool, found } as Answer)
    })
  return (
    <details>
      <summary>Source search</summary>
      <form
        className="stack pad"
        onSubmit={(e) => {
          e.preventDefault()
          ask({ q })
        }}
      >
        <div className="row">
          <select aria-label="Search for" value={tool} onChange={(e) => choose(e.target.value as Tool)}>
            {Object.entries(tools).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
          {exact ? (
            images.length > 0 && (
              <select aria-label="Image" value={image} onChange={(e) => setImage(e.target.value)}>
                {images.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            )
          ) : (
            <select aria-label="Source index" value={code} onChange={(e) => setCode(e.target.value)}>
              <option value="firmware">Firmware</option>
              <option value="tester">Tester</option>
            </select>
          )}
          <input
            aria-label="Search code"
            placeholder={
              exact
                ? 'Enter exact name'
                : tool === 'grep'
                  ? 'Enter regular expression'
                  : 'Enter symbol or text'
            }
            required
            value={q}
            onChange={(e) => set(e.target.value)}
          />
          <Button disabled={pending} type="submit">
            Search
          </Button>
        </div>
        <Notice>{error}</Notice>
        {answer?.tool === 'search' && <Hits found={answer.found} />}
        {answer?.tool === 'grep' && <Lines found={answer.found} />}
        {answer?.tool === 'function' && (
          <FunctionView found={answer.found} choose={(file, line) => ask({ q, file, line: String(line) })} />
        )}
        {answer?.tool === 'symbol' && <SymbolView found={answer.found} />}
      </form>
    </details>
  )
}

function Hits({ found }: { found: Hit[] }) {
  if (!found.length) return <p>No matches</p>
  return found.map((h, i) => (
    <Panel key={i} title={h.file + ' · ' + h.first}>
      <pre className="pad scroll">{h.text}</pre>
    </Panel>
  ))
}

function Lines({ found }: { found: Matches }) {
  if (!found.total) return <p>No matches</p>
  return (
    <Panel title={`${found.total.toLocaleString()} matches in ${found.files.toLocaleString()} files`}>
      <Table columns={['Place', 'Function', 'Text']}>
        {found.matches.map((m, i) => (
          <tr key={i}>
            <td>
              <code>{m.file + ':' + m.line}</code>
            </td>
            <td>{m.function || '—'}</td>
            <td>
              <code>{m.text}</code>
            </td>
          </tr>
        ))}
      </Table>
      {found.total > found.matches.length && <p className="pad">Only the first lines are shown.</p>}
    </Panel>
  )
}

function Links({ title, rows }: { title: string; rows?: CodeLink[] }) {
  if (!rows?.length) return null
  return (
    <Panel title={title + ' · ' + rows.length}>
      <Table columns={['Where', 'Proof', 'Coverage', 'Place', 'Text']}>
        {rows.map((r, i) => (
          <tr key={i}>
            <td>
              {r.function ?? r.where ?? r.in ?? '—'}
              {r.how && r.how !== 'call' && <small> {r.how}</small>}
            </td>
            <td>{r.proof ?? '—'}</td>
            <td>
              {r.state ?? '—'}
              {r.line_state && r.line_state !== r.state && <small> line: {r.line_state}</small>}
            </td>
            <td>
              <code>{r.file ? r.file + ':' + r.line : '—'}</code>
            </td>
            <td>
              <code>{r.text}</code>
              {r.may_reach && r.may_reach.length > 0 && <small> may reach {r.may_reach.join(', ')}</small>}
            </td>
          </tr>
        ))}
      </Table>
    </Panel>
  )
}

/** Values such as commands and messages, by the rules that a person confirmed. */
function Selections({ title, rows }: { title: string; rows?: Selection[] }) {
  if (!rows?.length) return null
  return (
    <Panel title={title + ' · ' + rows.length}>
      <Table columns={['Value', 'Function', 'Rule', 'Sent at', 'Place']}>
        {rows.map((r, i) => (
          <tr key={i}>
            <td>
              <code>{r.value}</code>
            </td>
            <td>{r.function}</td>
            <td>{r.rule}</td>
            <td>{Array.isArray(r.sent) ? <code>{r.sent.join(', ')}</code> : r.sent}</td>
            <td>
              <code>{r.file + ':' + r.line}</code>
            </td>
          </tr>
        ))}
      </Table>
    </Panel>
  )
}

function FunctionView({
  found: f,
  choose,
}: {
  found: CodeFunction
  choose: (file: string, line: number) => void
}) {
  const built = Object.entries(f.built_in ?? {}).map(([image, how]) => image + ': ' + how)
  return (
    <>
      {f.note && <p>{f.note}</p>}
      {f.choose?.map((c) => (
        <div key={c.file + c.first}>
          <Button onClick={() => choose(c.file, c.first)}>
            {c.name} · {c.file}:{c.first}
          </Button>
        </div>
      ))}
      {f.source && (
        <Panel title={f.name + ' · ' + f.file + ':' + f.first}>
          <p className="pad">{[f.state, ...built].join('　·　')}</p>
          <pre className="pad scroll">{f.source}</pre>
        </Panel>
      )}
      {f.callers?.length === 0 && f.referenced_by?.length === 0 && (
        <p>No caller, table or address found. That is no proof that nothing calls it.</p>
      )}
      <Selections title="Selected by" rows={f.selected_by} />
      <Links title="Called by" rows={f.callers} />
      <Links title="Address kept in" rows={f.referenced_by} />
      <Links title="Calls" rows={f.calls} />
      <Links title="Calls through pointers" rows={f.calls_through_pointers} />
    </>
  )
}

function SymbolView({ found: s }: { found: CodeSymbol }) {
  return (
    <>
      {s.definitions.map((d, i) => (
        <Panel key={i} title={d.kind + ' · ' + d.file + ':' + d.first}>
          <pre className="pad scroll">{d.text}</pre>
        </Panel>
      ))}
      {typeof s.active_values === 'string' && <p>{s.active_values}</p>}
      {Array.isArray(s.active_values) &&
        s.active_values.map((v, i) => (
          <p key={i}>
            Value in {v.image}: <code>{v.value || '(empty)'}</code> in {v.compiled_files} compiled files
          </p>
        ))}
      <Selections title="Selects" rows={s.selects} />
      <Links title="Written" rows={s.write} />
      <Links title="Address taken" rows={s.address} />
      <Links title="Called" rows={s.call} />
      <Links title="Tested by the preprocessor" rows={s.condition} />
      <Links title="Listed" rows={s.list} />
      <Links title="Read" rows={s.read} />
    </>
  )
}
