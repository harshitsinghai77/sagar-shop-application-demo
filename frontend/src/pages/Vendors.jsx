import { useEffect, useState } from 'react'
import { api } from '../api.js'
import History from '../components/History.jsx'
import { ChevronIcon, PhoneIcon, PlusIcon, StarIcon } from '../components/icons.jsx'
import PurchaseRow from '../components/PurchaseRow.jsx'
import SchemaForm, { initialValues, toBody } from '../components/SchemaForm.jsx'
import { Badge, Button, EmptyState, Notice, PageHeader, Segmented, Sheet, Spinner } from '../components/ui.jsx'
import vendorSchema from '../forms/vendor.json'
import { addDays, formatRupees, todayIST } from '../lib/format.js'
import { useVendors } from '../lib/store.js'

function VendorForm({ vendor, onSaved }) {
  const [values, setValues] = useState(() => initialValues(vendorSchema, vendor))
  const [errors, setErrors] = useState({})
  const [serverError, setServerError] = useState('')

  async function submit(e) {
    e.preventDefault()
    const { body, errors: found } = toBody(vendorSchema, values, { isEdit: !!vendor })
    setErrors(found)
    setServerError('')
    if (Object.keys(found).length) return
    try {
      const payload = { ...body, ...(vendor ? { version: vendor.version } : {}) }
      onSaved(await api(vendor ? `/vendors/${vendor.id}` : '/vendors', { method: vendor ? 'PUT' : 'POST', body: payload }))
    } catch (err) {
      setServerError(err.message)
    }
  }

  return (
    <form id="vendor-form" className="space-y-4" onSubmit={submit}>
      {serverError && <Notice>{serverError}</Notice>}
      <SchemaForm schema={vendorSchema} values={values} onChange={setValues} errors={errors} isEdit={!!vendor} />
    </form>
  )
}
function VendorPurchases({ vendor, isOwner }) {
  const [state, setState] = useState({ rows: null, unpaid: undefined, error: '' })
  useEffect(() => {
    let live = true
    const today = todayIST()
    api(`/purchases?vendor_id=${vendor.id}&from=${addDays(today, -365)}&to=${today}`)
      .then((body) => live && setState({ rows: body.purchases, unpaid: body.unpaid_total_paise, error: '' }))
      .catch((err) => live && setState({ rows: null, unpaid: undefined, error: err.message }))
    return () => {
      live = false
    }
  }, [vendor.id])

  if (state.error) return <Notice>{state.error}</Notice>
  if (!state.rows) return <Spinner />
  return (
    <>
      {isOwner && state.unpaid !== undefined && (
        <div className="mb-4 flex items-center justify-between rounded-xl bg-amber-50 px-4 py-3 ring-1 ring-inset ring-amber-200">
          <span className="text-sm font-medium text-amber-900">Unpaid to {vendor.name}</span>
          <span className="text-lg font-semibold tabular-nums text-amber-900">{formatRupees(state.unpaid)}</span>
        </div>
      )}
      {state.rows.length === 0 ? (
        <EmptyState title="No buys in the last year">Buys from this vendor show here.</EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
          {state.rows.map((purchase) => (
            <li key={purchase.id}>
              <PurchaseRow purchase={purchase} />
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function VendorSheet({ state, isOwner, onClose, onSaved }) {
  const [tab, setTab] = useState('details')
  const vendor = state?.vendor
  useEffect(() => setTab('details'), [vendor?.id])
  return (
    <Sheet
      open={!!state}
      onClose={onClose}
      title={vendor ? vendor.name : 'New vendor'}
      footer={
        isOwner &&
        tab === 'details' && (
          <>
            <Button variant="secondary" className="flex-1" onClick={onClose}>
              Cancel
            </Button>
            <Button className="flex-1" type="submit" form="vendor-form">
              {vendor ? 'Save changes' : 'Add vendor'}
            </Button>
          </>
        )
      }
    >
      {vendor && (
        <div className="mb-4">
          <Segmented
            options={[
              { value: 'details', label: 'Details' },
              { value: 'purchases', label: 'Purchases' },
              { value: 'history', label: 'History' },
            ]}
            value={tab}
            onChange={setTab}
          />
        </div>
      )}
      {tab === 'purchases' && vendor ? (
        <VendorPurchases vendor={vendor} isOwner={isOwner} />
      ) : tab === 'history' && vendor ? (
        <History kind="vendor" id={vendor.id} />
      ) : isOwner ? (
        <VendorForm key={vendor?.id || 'new'} vendor={vendor} onSaved={onSaved} />
      ) : vendor ? (
        <dl className="space-y-3 text-sm">
          <div>
            <dt className="text-zinc-500">Phone</dt>
            <dd className="font-medium">{vendor.phone ? <a href={`tel:${vendor.phone.replaceAll(' ', '')}`} className="underline">{vendor.phone}</a> : '—'}</dd>
          </div>
          <div>
            <dt className="text-zinc-500">Notes</dt>
            <dd>{vendor.notes || '—'}</dd>
          </div>
        </dl>
      ) : null}
    </Sheet>
  )
}

export default function Vendors({ me }) {
  const isOwner = me.role === 'owner'
  const { data: vendors, error, upsert } = useVendors()
  const [sheet, setSheet] = useState(null)

  if (error) return <Notice>{error}</Notice>
  if (!vendors) return <Spinner />

  return (
    <>
      <PageHeader
        title="Vendors"
        subtitle={`${vendors.filter((v) => v.active).length} active`}
        action={
          isOwner && (
            <Button onClick={() => setSheet({ vendor: null })}>
              <PlusIcon className="size-4" /> Add vendor
            </Button>
          )
        }
      />
      {vendors.length === 0 ? (
        <EmptyState title="No vendors yet" action={isOwner && <Button onClick={() => setSheet({ vendor: null })}>Add your main vendor</Button>}>
          {isOwner ? 'Add the vendors you buy from.' : 'The owner has not added vendors yet.'}
        </EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
          {vendors.map((vendor) => (
            <li key={vendor.id}>
              <button onClick={() => setSheet({ vendor })} className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-zinc-50">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <p className="truncate font-medium">{vendor.name}</p>
                    {vendor.is_main && (
                      <Badge tone="amber">
                        <StarIcon className="mr-0.5 size-3" /> Main
                      </Badge>
                    )}
                    {!vendor.active && <Badge>Inactive</Badge>}
                  </div>
                  {vendor.phone && (
                    <p className="mt-0.5 flex items-center gap-1 text-sm text-zinc-500">
                      <PhoneIcon className="size-3.5" /> {vendor.phone}
                    </p>
                  )}
                </div>
                <ChevronIcon className="size-4 shrink-0 text-zinc-300" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <VendorSheet
        state={sheet}
        isOwner={isOwner}
        onClose={() => setSheet(null)}
        onSaved={(saved) => {
          setSheet(null)
          upsert(saved)
        }}
      />
    </>
  )
}
