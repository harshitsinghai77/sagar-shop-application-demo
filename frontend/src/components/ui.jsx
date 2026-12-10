import { useEffect, useRef } from 'react'
import { SearchIcon, XIcon } from './icons.jsx'

const buttonVariants = {
  primary: 'bg-zinc-900 text-white hover:bg-zinc-800 active:bg-zinc-950',
  secondary: 'bg-white text-zinc-900 ring-1 ring-inset ring-zinc-200 hover:bg-zinc-50',
  ghost: 'text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900',
  danger: 'bg-white text-red-600 ring-1 ring-inset ring-red-200 hover:bg-red-50',
}

export function Button({ variant = 'primary', size = 'md', className = '', ...props }) {
  const sizes = { md: 'h-11 px-4 text-sm', lg: 'h-12 px-5 text-base', sm: 'h-11 px-3 text-sm' }
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-500 disabled:pointer-events-none disabled:opacity-50 ${sizes[size]} ${buttonVariants[variant]} ${className}`}
      {...props}
    />
  )
}

export function Field({ label, hint, error, children, className = '' }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1.5 block text-sm font-medium text-zinc-700">{label}</span>
      {children}
      {error ? <span className="mt-1.5 block text-sm text-red-600">{error}</span> : hint && <span className="mt-1.5 block text-xs text-zinc-500">{hint}</span>}
    </label>
  )
}

const control =
  'block w-full h-11 rounded-lg border-0 bg-white px-3 text-base text-zinc-900 ring-1 ring-inset ring-zinc-200 placeholder:text-zinc-400 focus:ring-2 focus:ring-amber-500 focus:outline-none sm:text-sm'

export function Input({ className = '', ...props }) {
  return <input className={`${control} ${className}`} {...props} />
}

export function Textarea({ className = '', ...props }) {
  return <textarea className={`${control} h-auto min-h-20 py-2 ${className}`} {...props} />
}

export function Select({ className = '', children, ...props }) {
  return (
    <select className={`${control} pr-8 ${className}`} {...props}>
      {children}
    </select>
  )
}

export function SearchInput({ value, onChange, placeholder = 'Search' }) {
  return (
    <div className="relative">
      <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-zinc-400" />
      <input
        type="search"
        name="search"
        aria-label={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className={`${control} pl-9`}
      />
    </div>
  )
}

export function Toggle({ checked, onChange, label, description, name }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-4 py-1">
      <span>
        <span className="block text-sm font-medium text-zinc-800">{label}</span>
        {description && <span className="block text-xs text-zinc-500">{description}</span>}
      </span>
      <input type="checkbox" name={name} className="peer sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span className="relative h-6 w-11 shrink-0 rounded-full bg-zinc-200 transition-colors peer-checked:bg-zinc-900 peer-focus-visible:outline-2 peer-focus-visible:outline-amber-500 after:absolute after:top-0.5 after:left-0.5 after:size-5 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:after:translate-x-5" />
    </label>
  )
}

export function Badge({ tone = 'neutral', children }) {
  const tones = {
    neutral: 'bg-zinc-100 text-zinc-600',
    amber: 'bg-amber-50 text-amber-700 ring-1 ring-inset ring-amber-200',
    red: 'bg-red-50 text-red-700 ring-1 ring-inset ring-red-200',
    green: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200',
  }
  return <span className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-xs font-medium ${tones[tone]}`}>{children}</span>
}

export function Notice({ tone = 'error', title, children }) {
  const tones = {
    error: 'bg-red-50 text-red-800 ring-red-200',
    warning: 'bg-amber-50 text-amber-900 ring-amber-200',
  }
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={`rounded-lg p-3 text-sm ring-1 ring-inset ${tones[tone]}`}>
      {title && <p className="font-medium">{title}</p>}
      {children}
    </div>
  )
}

export function EmptyState({ title, children, action, icon: Icon }) {
  return (
    <div className="rounded-xl border border-dashed border-zinc-300 px-6 py-12 text-center">
      {Icon && <Icon className="mx-auto mb-3 size-8 text-zinc-400" />}
      <p className="font-medium text-zinc-900">{title}</p>
      {children && <p className="mt-1 text-sm text-zinc-500">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function PageHeader({ title, subtitle, action }) {
  return (
    <div className="mb-5 flex items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-zinc-500">{subtitle}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  )
}

export function Segmented({ options, value, onChange }) {
  return (
    <div className="inline-flex rounded-lg bg-zinc-100 p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          onClick={() => onChange(option.value)}
          className={`h-11 rounded-md px-3 text-sm font-medium transition ${value === option.value ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-600 hover:text-zinc-900'}`}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

/** Bottom sheet on phones, centered dialog on larger screens. Uses native <dialog> for focus and Esc handling. */
export function Sheet({ open, onClose, title, children, footer }) {
  const ref = useRef(null)
  useEffect(() => {
    const dialog = ref.current
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className="m-0 mt-auto max-h-[92dvh] w-full max-w-none overflow-hidden rounded-t-2xl bg-white p-0 text-zinc-900 shadow-xl sm:m-auto sm:max-w-lg sm:rounded-2xl"
    >
      {open && (
        <div className="flex max-h-[92dvh] flex-col">
          <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-4">
            <h2 className="text-lg font-semibold">{title}</h2>
            <button type="button" onClick={onClose} className="-mr-2 flex size-11 items-center justify-center rounded-lg text-zinc-500 hover:bg-zinc-100" aria-label="Close">
              <XIcon />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto overscroll-contain px-5 pt-4 pb-[max(1rem,env(safe-area-inset-bottom))]">{children}</div>
          {footer && <div className="flex gap-2 border-t border-zinc-100 px-5 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">{footer}</div>}
        </div>
      )}
    </dialog>
  )
}

/** Short confirmation above the bottom nav. Clears itself after a few seconds. */
export function Toast({ message, onDone }) {
  useEffect(() => {
    if (!message) return
    const timer = setTimeout(onDone, 3500)
    return () => clearTimeout(timer)
  }, [message, onDone])
  if (!message) return null
  return (
    <div role="status" className="fixed inset-x-4 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-30 mx-auto max-w-sm rounded-xl bg-zinc-900 px-4 py-3 text-center text-sm font-medium text-white shadow-lg md:bottom-6">
      {message}
    </div>
  )
}

/** Placeholder bars shaped like BarChart while a report loads. Same height, so the page does not jump. */
export function ChartSkeleton() {
  const heights = [45, 70, 35, 85, 55, 65, 40]
  return (
    <div role="status" aria-label="Loading chart" className="flex h-44 animate-pulse items-stretch gap-1.5 sm:gap-2">
      {heights.map((h, i) => (
        <div key={i} className="flex min-w-0 flex-1 flex-col">
          <div className="relative flex-1">
            <div className="absolute inset-x-0 bottom-0 rounded-t-md bg-zinc-100" style={{ height: `${h}%` }} />
          </div>
          <span className="h-6" />
        </div>
      ))}
    </div>
  )
}

export function Spinner() {
  return <div className="mx-auto my-12 size-6 animate-spin rounded-full border-2 border-zinc-200 border-t-zinc-900" role="status" aria-label="Loading" />
}
