import { useEffect, useState } from 'react'
import { api } from '../api.js'
import ComplaintSheet from '../components/ComplaintSheet.jsx'
import Combobox, { normalize } from '../components/Combobox.jsx'
import { PlusIcon } from '../components/icons.jsx'
import NewComplaintSheet from '../components/NewComplaintSheet.jsx'
import { Badge, Button, EmptyState, Notice, PageHeader, Segmented, Select, Spinner, Toast } from '../components/ui.jsx'
import { formatDay } from '../lib/format.js'
import { useItems, useVendors } from '../lib/store.js'

/** `#/complaints/<id>` opens one complaint. `#/complaints?batch_id=<id>` shows the complaints of one batch (COMP-4). */
function readHash(hash) {
  const [path, query = ''] = hash.slice(1).split('?')
  return { id: path.match(/^\/complaints\/([^/]+)/)?.[1] ?? null, batchId: new URLSearchParams(query).get('batch_id') || '' }
}

function useHash() {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const onHash = () => setHash(window.location.hash)
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  return hash
}

function ComplaintRow({ complaint }) {
  const open = complaint.status === 'open'
  return (
    <a href={`#/complaints/${complaint.id}`} className="flex items-start gap-3 px-4 py-3.5 hover:bg-zinc-50">
      <div className="min-w-0 flex-1">
        <p className="font-medium">{complaint.item_name}</p>
        <p className="mt-0.5 truncate text-sm text-zinc-700">{complaint.description}</p>
        <p className="mt-0.5 truncate text-xs text-zinc-500">
          {[formatDay(complaint.purchase_date), complaint.customer_name, complaint.vendor_name || 'Batch not linked'].filter(Boolean).join(' · ')}
        </p>
      </div>
      <Badge tone={open ? 'amber' : 'green'}>{open ? 'Open' : 'Resolved'}</Badge>
    </a>
  )
}

/** COMP-1 to COMP-4. Open and resolved complaints, filtered by item, vendor or one batch. Owner and staff use the same view. */
export default function Complaints() {
  const items = useItems()
  const vendors = useVendors()
  const hash = useHash()
  const { id: openId, batchId } = readHash(hash)
  const [status, setStatus] = useState('open')
  const [itemText, setItemText] = useState('')
  const [vendorId, setVendorId] = useState('')
  const [creating, setCreating] = useState(false)
  const [rev, setRev] = useState(0)
  const [toast, setToast] = useState('')
  const [list, setList] = useState({ query: '', rows: null, counts: null, error: '' })

  const itemOptions = (items.data ?? []).filter((i) => !i.merged_into).map((i) => ({ value: i.id, label: i.name, hint: i.category }))
  // The item filter applies once the typed text is exactly an item from the list.
  const itemId = itemOptions.find((o) => normalize(o.label) === normalize(itemText))?.value ?? ''

  const params = new URLSearchParams({ status })
  if (itemId) params.set('item_id', itemId)
  if (vendorId) params.set('vendor_id', vendorId)
  if (batchId) params.set('batch_id', batchId)
  const query = params.toString()

  useEffect(() => {
    let current = true
    api(`/complaints?${query}`)
      .then((data) => current && setList({ query, rows: data.complaints, counts: data.counts, error: '' }))
      .catch((err) => current && setList({ query, rows: null, counts: null, error: err.message }))
    return () => {
      current = false
    }
  }, [query, rev])

  const loadError = items.error || vendors.error
  if (loadError) return <Notice>{loadError}</Notice>
  if (!items.data || !vendors.data) return <Spinner />

  const loaded = list.query === query
  const counts = list.counts ?? { open: 0, resolved: 0 }

  return (
    <>
      <PageHeader
        title="Complaints"
        subtitle="Customer complaints about bought items"
        action={
          <Button onClick={() => setCreating(true)}>
            <PlusIcon className="size-4" />
            <span className="sm:hidden">New</span>
            <span className="hidden sm:inline">New complaint</span>
          </Button>
        }
      />

      <div className="mb-4">
        <Segmented
          options={[
            { value: 'open', label: `Open · ${counts.open}` },
            { value: 'resolved', label: `Resolved · ${counts.resolved}` },
          ]}
          value={status}
          onChange={setStatus}
        />
      </div>

      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <Combobox name="item" value={itemText} onChange={setItemText} options={itemOptions} onSelect={(o) => setItemText(o.label)} placeholder="Filter by item" />
        <Select name="vendor" aria-label="Filter by vendor" value={vendorId} onChange={(e) => setVendorId(e.target.value)}>
          <option value="">All vendors</option>
          {vendors.data.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </Select>
      </div>

      {batchId && (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-lg bg-zinc-100 px-4 py-2.5 text-sm">
          <span>Showing complaints for one batch</span>
          <a href="#/complaints" className="font-medium text-zinc-900 underline underline-offset-4">
            Show all
          </a>
        </div>
      )}

      {list.error ? (
        <Notice>{list.error}</Notice>
      ) : !loaded || !list.rows ? (
        <Spinner />
      ) : list.rows.length === 0 ? (
        <EmptyState title={status === 'open' ? 'No open complaints' : 'No resolved complaints'}>
          {status === 'open' ? 'Complaints you log show here until they are resolved.' : 'Resolved complaints keep their note here.'}
        </EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
          {list.rows.map((complaint) => (
            <li key={complaint.id}>
              <ComplaintRow complaint={complaint} />
            </li>
          ))}
        </ul>
      )}

      {creating && (
        <NewComplaintSheet
          items={items.data}
          onClose={() => setCreating(false)}
          onSaved={() => {
            setCreating(false)
            setToast('Complaint logged')
            setRev((n) => n + 1)
          }}
        />
      )}
      {openId && (
        <ComplaintSheet
          key={openId}
          id={openId}
          onClose={() => (window.location.hash = batchId ? `#/complaints?batch_id=${batchId}` : '#/complaints')}
          onChanged={() => setRev((n) => n + 1)}
        />
      )}
      <Toast message={toast} onDone={() => setToast('')} />
    </>
  )
}
