import { useEffect, useId, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { IconButton } from './Button'

type Content = { children: ReactNode }

export function Dialog({ title, children, close }: Content & { title: string; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog aria-labelledby={id} ref={ref} onCancel={close}>
      <header className="panel-title">
        <h2 id={id}>{title}</h2>
        <IconButton label="Close" onClick={close}>
          <X />
        </IconButton>
      </header>
      <div className="pad">{children}</div>
    </dialog>
  )
}
