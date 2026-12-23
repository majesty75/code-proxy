// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import '../../test/dom'
import { AreaChart, Bars, StackedBar } from '.'
import { compact, ticks } from './scale'

it('chooses round axis values that hold the largest one', () => {
  expect(ticks(210)).toEqual([0, 100, 200, 300])
  expect(ticks(100)).toEqual([0, 25, 50, 75, 100])
  expect(ticks(0)).toEqual([0, 1])
  for (const max of [0.3, 7, 999, 12_345]) expect(ticks(max).at(-1)).toBeGreaterThanOrEqual(max * 0.99)
  expect(compact(12_400)).toBe('12.4K')
})

it('shows the nearest point under the pointer and selects it with a click', () => {
  const select = vi.fn<(index: number) => void>()
  render(
    <AreaChart
      label="Rate"
      points={[1, 2, 3].map((at) => ({ at, value: at * 10, label: 'Point ' + at }))}
      format={String}
      axis={(p) => String(p.at)}
      onSelect={select}
    />,
  )
  const chart = screen.getByRole('img', { name: 'Rate' })
  chart.getBoundingClientRect = () => ({ left: 0, width: 640 }) as DOMRect
  expect(screen.queryByText('Point 2')).toBeNull()
  fireEvent.pointerMove(chart, { clientX: 430 })
  expect(screen.getByText('Point 2')).toBeTruthy()
  fireEvent.click(chart)
  expect(select).toHaveBeenCalledWith(1)
})

it('names every part of a bar, also an empty one, and draws no bar for a missing value', () => {
  const { container } = render(
    <>
      <StackedBar
        label="Lines"
        format={String}
        segments={[
          { label: 'Reached', value: 3, series: 1 },
          { label: 'New', value: 0, series: 2 },
        ]}
      />
      <Bars
        label="Times"
        rows={[{ label: 'Review', bars: [{ value: null, text: 'Not measured', series: 1 }] }]}
      />
    </>,
  )
  expect(screen.getByText(/New/)).toBeTruthy()
  expect(container.querySelectorAll('.track i')).toHaveLength(1)
  expect(screen.getByText('Not measured')).toBeTruthy()
  expect(container.querySelectorAll('.bar-line i')).toHaveLength(0)
})
