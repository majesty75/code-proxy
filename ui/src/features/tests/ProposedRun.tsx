import type { ComponentProps } from 'react'
import { Button, Empty } from '../../components/ui'
import type { TestProposal } from '../../lib/api'
import { useRead } from '../../lib/async'
import { NewRun } from '../runs/NewRun'

/** A new test run that is filled in from an approved proposal. */
export function ProposedRun({ id, ...props }: ComponentProps<typeof NewRun> & { id: number }) {
  const { data, error } = useRead<TestProposal[]>('projects/' + props.project.id + '/tests')
  const proposal = data?.find((p) => p.id === id)
  if (proposal?.state === 'approved') return <NewRun {...props} proposal={proposal} />
  return (
    <Empty>
      {error || (data ? 'This test proposal is not approved.' : 'Loading the test proposal…')}
      {(error || data) && <Button onClick={() => props.go('tests', String(id))}>Test writer</Button>}
    </Empty>
  )
}
