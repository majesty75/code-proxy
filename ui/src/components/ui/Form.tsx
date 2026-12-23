import type { ComponentProps, ReactNode } from 'react'

type Content = { children: ReactNode }

export function Field({ label, children }: Content & { label: string }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  )
}

export function Input({ label, placeholder, ...props }: ComponentProps<'input'> & { label: string }) {
  return (
    <Field label={label}>
      <input placeholder={placeholder ?? 'Enter ' + label.toLowerCase()} {...props} />
    </Field>
  )
}

export function Select({ label, ...props }: ComponentProps<'select'> & { label: string }) {
  return (
    <Field label={label}>
      <select {...props} />
    </Field>
  )
}

export function Toggle({
  checked,
  onChange,
  children,
  disabled,
}: Content & { checked: boolean; onChange: (on: boolean) => void; disabled?: boolean }) {
  return (
    <label className="toggle">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      {children}
    </label>
  )
}
