import type { ComponentProps } from 'react'

type Action = ComponentProps<'button'> & { variant?: 'primary' | 'plain' | 'ghost' | 'link' | 'danger' }

export function Button({ variant = 'plain', className = '', type = 'button', ...props }: Action) {
  return <button type={type} className={['btn', variant, className].join(' ')} {...props} />
}

export function IconButton({ label, ...props }: Action & { label: string }) {
  return <Button variant="ghost" className="square" title={label} aria-label={label} {...props} />
}
