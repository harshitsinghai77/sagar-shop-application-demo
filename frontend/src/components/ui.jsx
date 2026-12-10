const buttonStyles = {
  primary: 'bg-orange-700 text-white hover:bg-orange-800 active:bg-orange-900',
  secondary: 'bg-white text-orange-900 ring-1 ring-orange-300 hover:bg-orange-50',
  danger: 'bg-red-600 text-white hover:bg-red-700',
  ghost: 'text-orange-900 hover:bg-orange-100',
}

export function Button({ variant = 'primary', className = '', ...props }) {
  return (
    <button
      className={`min-h-12 rounded-xl px-4 text-base font-semibold transition disabled:opacity-50 ${buttonStyles[variant]} ${className}`}
      {...props}
    />
  )
}

export function Field({ label, hint, error, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium text-stone-700">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-xs text-stone-500">{hint}</span>}
      {error && <span className="mt-1 block text-sm text-red-700">{error}</span>}
    </label>
  )
}

const inputClass =
  'block w-full min-h-12 rounded-xl border border-stone-300 bg-white px-3 text-base text-stone-900 focus:border-orange-600 focus:outline-none focus:ring-2 focus:ring-orange-200'

export function Input(props) {
  return <input className={inputClass} {...props} />
}

export function Select({ children, ...props }) {
  return (
    <select className={inputClass} {...props}>
      {children}
    </select>
  )
}

export function Card({ className = '', ...props }) {
  return <div className={`rounded-2xl bg-white p-4 shadow-sm ring-1 ring-stone-200 ${className}`} {...props} />
}

export function Alert({ tone = 'error', children }) {
  const tones = {
    error: 'bg-red-50 text-red-800 ring-red-200',
    warning: 'bg-amber-50 text-amber-900 ring-amber-200',
    success: 'bg-green-50 text-green-800 ring-green-200',
  }
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={`rounded-xl p-3 text-sm ring-1 ${tones[tone]}`}>
      {children}
    </div>
  )
}

export function Badge({ tone = 'neutral', children }) {
  const tones = {
    neutral: 'bg-stone-100 text-stone-700',
    good: 'bg-green-100 text-green-800',
    bad: 'bg-red-100 text-red-800',
    warn: 'bg-amber-100 text-amber-900',
  }
  return <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${tones[tone]}`}>{children}</span>
}
