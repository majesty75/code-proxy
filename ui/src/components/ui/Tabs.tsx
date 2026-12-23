export function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
}: {
  items: readonly T[]
  value: T
  onChange: (value: T) => void
  label: string
}) {
  return (
    <nav aria-label={label} className="tabs">
      {items.map((item) => (
        <button key={item} aria-current={item === value ? 'page' : undefined} onClick={() => onChange(item)}>
          {item}
        </button>
      ))}
    </nav>
  )
}
