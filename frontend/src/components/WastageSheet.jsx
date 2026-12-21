import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { formatDateTime, formatQty, formatRupees, packLabel, WASTE_REASON_LABELS } from '../lib/format.js'
import History from './History.jsx'
import { Button, Notice, Segmented, Sheet, Spinner } from './ui.jsx'

/** One wastage entry (WASTE-5, AUD-2). Entries are never edited. The owner can void a wrong one, which puts the packs back. */
export default function WastageSheet({ id, isOwner, onClose, onChanged }) {
  const [entry, setEntry] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [tab, setTab] = useState('details')
  const [confirmVoid, setConfirmVoid] = useState(false)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    api(`/wastage/${id}`)
      .then(setEntry)
      .catch((err) => setLoadError(err.message))
  }, [id])

  async function voidEntry() {
    setBusy(true)
    setActionError('')
    try {
      const voided = await api(`/wastage/${id}?version=${entry.version}`, { method: 'DELETE' })
      setEntry({ ...entry, ...voided, deleted: true })
      setConfirmVoid(false)
      onChanged()
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet open onClose={onClose} title={entry ? `${entry.item_name} · ${packLabel(entry.pack_size)}` : 'Wastage'}>
      {!entry ? (
        loadError ? <Notice>{loadError}</Notice> : <Spinner />
      ) : (
        <>
          <div className="mb-4">
            <Segmented
              options={[
                { value: 'details', label: 'Details' },
                { value: 'history', label: 'History' },
              ]}
              value={tab}
              onChange={setTab}
            />
          </div>

          {tab === 'history' ? (
            <History kind="waste" id={id} />
          ) : (
            <div className="space-y-6">
              {entry.deleted && (
                <Notice tone="warning" title="This entry was voided">
                  Its packs went back to stock. The record stays in history.
                </Notice>
              )}
              {actionError && <Notice>{actionError}</Notice>}

              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                <div>
                  <dt className="text-zinc-500">{entry.pack_size === 'loose' ? 'Weight' : 'Packs'}</dt>
                  <dd className="font-medium">{formatQty(entry.quantity, entry.pack_size)}</dd>
                </div>
                <div>
                  <dt className="text-zinc-500">Reason</dt>
                  <dd className="font-medium">{WASTE_REASON_LABELS[entry.reason]}</dd>
                </div>
                <div>
                  <dt className="text-zinc-500">Wasted at</dt>
                  <dd className="font-medium">{formatDateTime(entry.wasted_at)}</dd>
                </div>
                <div>
                  <dt className="text-zinc-500">Entered by</dt>
                  <dd className="font-medium">
                    {entry.created_by} · {formatDateTime(entry.created_at)}
                  </dd>
                </div>
                <div>
                  <dt className="text-zinc-500">Vendor</dt>
                  <dd className="font-medium">{entry.vendor_name}</dd>
                </div>
                {isOwner && (
                  <div>
                    <dt className="text-zinc-500">Loss</dt>
                    <dd className="font-semibold">{formatRupees(entry.loss_paise)}</dd>
                  </div>
                )}
                {entry.note && (
                  <div className="col-span-2">
                    <dt className="text-zinc-500">Note</dt>
                    <dd className="font-medium whitespace-pre-line">{entry.note}</dd>
                  </div>
                )}
              </dl>

              {isOwner && !entry.deleted && (
                <section className="border-t border-zinc-100 pt-4">
                  {confirmVoid ? (
                    <div className="space-y-3">
                      <p className="text-sm font-medium text-zinc-800">Void this entry? The packs go back to the batch.</p>
                      <div className="flex gap-2">
                        <Button variant="secondary" className="flex-1" onClick={() => setConfirmVoid(false)}>
                          Keep entry
                        </Button>
                        <Button variant="danger" className="flex-1" onClick={voidEntry} disabled={busy}>
                          Yes, void
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <Button variant="danger" className="w-full" onClick={() => setConfirmVoid(true)}>
                      Void entry
                    </Button>
                  )}
                </section>
              )}
            </div>
          )}
        </>
      )}
    </Sheet>
  )
}
