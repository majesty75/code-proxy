/** A color of the chart palette. It belongs to a meaning and does not change with the order. */
type Series = 1 | 2 | 3 | 4 | 'rest'
type Segment = { label: string; value: number; series: Series }

function Key({ series, children }: { series: Series; children: string }) {
  return (
    <span className="key">
      <i className={'series-' + series} />
      {children}
    </span>
  )
}

/** Parts of a whole. The legend carries the values, so nothing depends on color or hovering. */
export function StackedBar({
  label,
  segments,
  format,
}: {
  label: string
  segments: Segment[]
  format: (value: number) => string
}) {
  const shown = segments.filter((s) => s.value > 0)
  return (
    <figure className="stacked" aria-label={label}>
      <div className="track">
        {shown.map((s) => (
          <i
            key={s.label}
            className={'series-' + s.series}
            style={{ flexGrow: s.value }}
            title={s.label + ' · ' + format(s.value)}
          />
        ))}
      </div>
      <figcaption>
        {segments.map((s) => (
          <Key key={s.label} series={s.series}>
            {s.label + '　' + format(s.value)}
          </Key>
        ))}
      </figcaption>
    </figure>
  )
}

type Bar = { value: number | null; text: string; series: Series }
/** Horizontal bars on one scale, one or more per row. A missing value has no bar, only its text. */
export function Bars({
  label,
  rows,
  max,
  legend,
}: {
  label: string
  rows: { label: string; bars: Bar[] }[]
  max?: number
  legend?: { label: string; series: Series }[]
}) {
  const top = max ?? Math.max(0, ...rows.flatMap((r) => r.bars.map((b) => b.value ?? 0)))
  return (
    <figure className="bars" aria-label={label}>
      {legend && (
        <figcaption>
          {legend.map((entry) => (
            <Key key={entry.label} series={entry.series}>
              {entry.label}
            </Key>
          ))}
        </figcaption>
      )}
      {rows.map((row) => (
        <div className="bar-row" key={row.label}>
          <span>{row.label}</span>
          <div>
            {row.bars.map((bar, i) => (
              <div className="bar-line" key={i} title={row.label + ' · ' + bar.text}>
                {!!bar.value && (
                  <i
                    className={'series-' + bar.series}
                    style={{ width: top && bar.value ? Math.min(100, (100 * bar.value) / top) + '%' : 0 }}
                  />
                )}
                <small>{bar.text}</small>
              </div>
            ))}
          </div>
        </div>
      ))}
    </figure>
  )
}
