import { useEffect, useState } from 'react'
import { api, ApiError } from '../api.js'
import { formatDateTime, formatDay, PACK_LABELS, utcIsoToIst } from '../lib/format.js'
import History from './History.jsx'
import { Badge, Button, Field, Notice, Segmented, Sheet, Spinner, Textarea } from './ui.jsx'

const MAX_NOTE = 500
const CONFLICT = 'Someone else changed this complaint. Close it and open it again to see the latest.'

function Detail({ label, children, wide }) {
  return (
    <div className={wide ? 'col-span-2' : ''}>
      <dt className="text-zinc-500">{label}</dt>
      <dd className="font-medium whitespace-pre-line">{children}</dd>
    </div>
  )
}

/** COMP-1 to COMP-3, AUD-2. A complaint is never deleted. Resolving needs a note; reopening keeps the note. */
export default function ComplaintSheet({ id, onClose, onChanged }) {
  const [entry, setEntry] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [tab, setTab] = useState('details')
  const [note, setNote] = useState('')
  const [noteError, setNoteError] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    api(`/complaints/${id}`)
      .then(setEntry)
      .catch((err) => setLoadError(err.message))
  }, [id])

  async function update(patch) {
    setBusy(true)
    setActionError('')
    try {
      // version guards against a second person changing the same complaint (409).
      const saved = await api(`/complaints/${id}`, { method: 'PUT', body: { version: entry.version, ...patch } })
      setEntry(saved)
      setNote('')
      onChanged()
    } catch (err) {
      setActionError(err instanceof ApiError && err.status === 409 ? CONFLICT : err.message)
    } finally {
      setBusy(false)
    }
  }

  function resolve() {
    const text = note.trim()
    if (!text) return setNoteError('Write what was done before resolving')
    if (text.length > MAX_NOTE) return setNoteError(`At most ${MAX_NOTE} characters`)
    setNoteError('')
    update({ status: 'resolved', resolution_note: text })
  }

  const open = entry?.status === 'open'
  return (
    <Sheet open onClose={onClose} title={entry ? `Complaint · ${entry.item_name}` : 'Complaint'}>
      {!entry ? (
        loadError ? <Notice>{loadError}</Notice> : <Spinner />
      ) : (
        <>
          <div className="mb-4 flex items-center justify-between gap-3">
            <Segmented
              options={[
                { value: 'details', label: 'Details' },
                { value: 'history', label: 'History' },
              ]}
              value={tab}
              onChange={setTab}
            />
            <Badge tone={open ? 'amber' : 'green'}>{open ? 'Open' : 'Resolved'}</Badge>
          </div>

          {tab === 'history' ? (
            <History kind="complaint" id={id} />
          ) : (
            <div className="space-y-6">
              {actionError && <Notice>{actionError}</Notice>}

              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                <Detail label="Bought on">{formatDateTime(entry.purchased_at)}</Detail>
                <Detail label="Logged by">
                  {entry.created_by} · {formatDateTime(entry.created_at)}
                </Detail>
                <Detail label="Customer">{entry.customer_name || '—'}</Detail>
                <Detail label="Phone">{entry.customer_phone ? <a href={`tel:${entry.customer_phone.replace(/\s/g, '')}`} className="underline underline-offset-4">{entry.customer_phone}</a> : '—'}</Detail>
                <Detail label="Batch" wide>
                  {entry.batch_id
                    ? `${PACK_LABELS[entry.pack_size]} · ${entry.vendor_name} · arrived ${formatDay(utcIsoToIst(entry.batch_arrived_at).date)}`
                    : 'Not linked to a batch'}
                </Detail>
                <Detail label="What happened" wide>
                  {entry.description}
                </Detail>
                {!open && (
                  <>
                    <Detail label="Resolution" wide>
                      {entry.resolution_note}
                    </Detail>
                    <Detail label="Resolved by">
                      {entry.resolved_by} · {formatDateTime(entry.resolved_at)}
                    </Detail>
                  </>
                )}
              </dl>

              <section className="border-t border-zinc-100 pt-4">
                {open ? (
                  <div className="space-y-3">
                    <Field label="What was done" hint="Required. Saved with the complaint." error={noteError}>
                      <Textarea name="resolution_note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} aria-invalid={!!noteError || undefined} />
                    </Field>
                    <Button className="w-full" onClick={resolve} disabled={busy}>
                      Resolve complaint
                    </Button>
                  </div>
                ) : (
                  <Button variant="secondary" className="w-full" onClick={() => update({ status: 'open' })} disabled={busy}>
                    Reopen complaint
                  </Button>
                )}
              </section>
            </div>
          )}
        </>
      )}
    </Sheet>
  )
}
