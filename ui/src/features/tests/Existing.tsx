import { useState } from 'react'
import { Button, Empty, Notice, Panel, SortTable } from '../../components/ui'
import type { Project, TestCase } from '../../lib/api'
import { useRead } from '../../lib/async'
import type { Navigate } from '../../app/navigation'
import { noun } from '../runs/metrics'

const MOST = 200 // Rows at once. A tester can have thousands of tests.
const words = (t: TestCase) => [t.name, t.short, t.category, ...t.parameters].join(' ').toLowerCase()

/** The tests that the agent can choose from, as the harness reads them from the tester source. */
export function Existing({ project, path, go }: { project: Project; path: string; go: Navigate }) {
  const [text, search] = useState('')
  const { macro } = project.settings.tests
  const { data, error } = useRead<TestCase[]>(
    project.tester_root && macro ? path + '/list' : null,
    [project.state, macro].join(),
  )
  if (!project.tester_root || !macro)
    return (
      <Empty>
        {project.tester_root
          ? 'Enter the macro that registers a test in the tester source.'
          : 'Add the source folder of the tester first.'}
        <Button onClick={() => go('setup', project.tester_root ? '4' : undefined)}>Project setup</Button>
      </Empty>
    )
  const typed = text.toLowerCase().split(/\s+/).filter(Boolean)
  const found = (data ?? []).filter((t) => typed.every((word) => words(t).includes(word)))
  return (
    <div className="stack">
      <div className="row">
        <input
          aria-label="Search tests"
          placeholder="Enter test, category or parameter"
          value={text}
          onChange={(e) => search(e.target.value)}
        />
      </div>
      <Notice>{error}</Notice>
      {!data && !error && <Empty>Reading the tester source…</Empty>}
      {data && !data.length && (
        <Empty>
          No line of the tester source uses {macro}.
          <Button onClick={() => go('setup', '4')}>Project setup</Button>
        </Empty>
      )}
      {!!data?.length && (
        <Panel
          title="Tests in the tester source"
          action={
            <small>
              {found.length > MOST ? 'First ' + MOST + ' of ' : ''}
              {noun(found.length, 'test')}
            </small>
          }
        >
          {found.length ? (
            <SortTable
              columns={[
                { title: 'Test', by: (t) => t.name },
                { title: 'Short name', by: (t) => t.short },
                { title: 'Category', by: (t) => t.category },
                { title: 'Parameters', by: (t) => t.parameters.length },
                { title: 'Place', by: (t) => t.file || t.registered },
              ]}
              rows={found.length > MOST ? found.slice(0, MOST) : found}
            >
              {(t) => (
                <tr key={t.name}>
                  <td className="mono">{t.name}</td>
                  <td className="mono">{t.short || '—'}</td>
                  <td>{t.category || '—'}</td>
                  <td className="wrap">
                    <code>{t.parameters.join(', ')}</code>
                    {!t.parameters.length && t.parameters_complete && 'None'}
                    {!t.parameters_complete && (
                      <small> {t.file ? 'The list may be incomplete' : 'Function not found'}</small>
                    )}
                  </td>
                  <td>
                    <code>{t.file ? t.file + ':' + t.line : t.registered}</code>
                  </td>
                </tr>
              )}
            </SortTable>
          ) : (
            <Empty>No matches</Empty>
          )}
        </Panel>
      )}
    </div>
  )
}
