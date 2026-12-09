import { Component } from 'react'
import { Button } from './ui.jsx'

/** Shows a calm message instead of a blank screen when one page throws while rendering. React only supports this as a class. */
export default class ErrorBoundary extends Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div role="alert" className="rounded-xl bg-white p-6 text-center ring-1 ring-zinc-200">
        <p className="font-medium text-zinc-900">Something went wrong on this page</p>
        <p className="mt-1 text-sm text-zinc-500">Saved changes are kept. Reload to try again.</p>
        <Button className="mt-4" onClick={() => window.location.reload()}>
          Reload
        </Button>
      </div>
    )
  }
}
