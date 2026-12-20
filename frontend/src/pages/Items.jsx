import { useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError } from '../api.js'
import { normalize } from '../components/Combobox.jsx'
import History from '../components/History.jsx'
import { ChevronIcon, PlusIcon } from '../components/icons.jsx'
import SchemaForm, { initialValues, toBody } from '../components/SchemaForm.jsx'
import itemSchema from '../forms/item.json'
import { Badge, Button, EmptyState, Notice, PageHeader, SearchInput, Segmented, Select, Sheet, Spinner } from '../components/ui.jsx'
import { formatRupees, loosePrice, loosePriceText, packLabel } from '../lib/format.js'
import { useItems } from '../lib/store.js'

function ItemForm({ item, items, categories, onSaved, onOpenItem }) {
  const loose = item && loosePrice(item)
  const [values, setValues] = useState(() => initialValues(itemSchema, item && { ...item, price_paise: loose.paise, price_grams: loose.grams }))
  const [errors, setErrors] = useState({})
  const [serverError, setServerError] = useState('')
  const [similar, setSimilar] = useState(null)
  const [busy, setBusy] = useState(false)
  const [mergeInto, setMergeInto] = useState('')

  const others = useMemo(() => items.filter((i) => i.id !== item?.id), [items, item])
  const duplicate = values.name.trim() && others.find((i) => normalize(i.name) === normalize(values.name))
  const lookups = {
    name: {
      options: others.map((i) => ({ value: i.id, label: i.name, hint: i.active ? i.category : `${i.category} · inactive` })),
      onSelect: (option) => onOpenItem(option.value),
      createLabel: item ? undefined : (text) => `Add "${text}" as a new item`,
      invalid: !!duplicate,
      note: duplicate && (
        <span className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-red-600">
          {duplicate.name} already exists.
          <Button type="button" size="sm" variant="secondary" onClick={() => onOpenItem(duplicate.id)}>
            Open it
          </Button>
        </span>
      ),
    },
    category: { options: categories.map((c) => ({ value: c, label: c })) },
  }

  async function save(confirmSimilar = false) {
    const { body, errors: found } = toBody(itemSchema, values, { isEdit: !!item })
    if (duplicate) found.name = ' '
    const sameCategory = categories.find((c) => normalize(c) === normalize(body.category || ''))
    if (sameCategory) body.category = sameCategory
    setErrors(found)
    setServerError('')
    if (Object.keys(found).length) return
    setBusy(true)
    try {
      const payload = { ...body, confirm_similar: confirmSimilar, ...(item ? { version: item.version } : {}) }
      onSaved(await api(item ? `/items/${item.id}` : '/items', { method: item ? 'PUT' : 'POST', body: payload }))
    } catch (err) {
      if (err instanceof ApiError && err.body?.code === 'similar') setSimilar(err.body.similar)
      else setServerError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function merge() {
    setBusy(true)
    setServerError('')
    try {
      onSaved(await api(`/items/${item.id}/merge`, { method: 'POST', body: { into: mergeInto, version: item.version } }))
    } catch (err) {
      setServerError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const mergeTargets = items.filter((i) => item && i.id !== item.id && i.active && !i.merged_into)

  return (
    <form
      id="item-form"
      className="space-y-6"
      onSubmit={(e) => {
        e.preventDefault()
        save(false)
      }}
    >
      {serverError && <Notice>{serverError}</Notice>}
      {similar && (
        <Notice tone="warning" title="A similar item already exists">
          <ul className="mt-2 space-y-2">
            {similar.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-2">
                <span>
                  {s.name} <span className="text-amber-700">· {s.category}</span>
                </span>
                <Button type="button" size="sm" variant="secondary" onClick={() => onOpenItem(s.id)}>
                  Use this
                </Button>
              </li>
            ))}
          </ul>
          <Button type="button" size="sm" variant="secondary" className="mt-2" onClick={() => save(true)} disabled={busy}>
            No, add "{values.name}" as a new item
          </Button>
        </Notice>
      )}
      <SchemaForm
        schema={itemSchema}
        values={values}
        onChange={(next) => {
          if (next.name !== values.name) setSimilar(null)
          setValues(next)
        }}
        errors={errors}
        isEdit={!!item}
        lookups={lookups}
      />
      {mergeTargets.length > 0 && (
        <div className="rounded-lg bg-zinc-50 p-3">
          <p className="text-sm font-medium text-zinc-700">Duplicate of another item?</p>
          <p className="mb-2 text-xs text-zinc-500">Merging retires this item and points it to the one you pick. History is kept.</p>
          <div className="flex gap-2">
            <Select name="merge_into" value={mergeInto} onChange={(e) => setMergeInto(e.target.value)} aria-label="Merge into">
              <option value="">Choose item…</option>
              {mergeTargets.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
            </Select>
            <Button type="button" variant="danger" disabled={!mergeInto || busy} onClick={merge}>
              Merge
            </Button>
          </div>
        </div>
      )}
      <button type="submit" hidden disabled={busy} />
    </form>
  )
}
function ItemDetails({ item }) {
  return (
    <dl className="grid grid-cols-2 gap-4 text-sm">
      <div>
        <dt className="text-zinc-500">Category</dt>
        <dd className="font-medium">{item.category}</dd>
      </div>
      <div>
        <dt className="text-zinc-500">Shelf life</dt>
        <dd className="font-medium">{item.shelf_life_days} days</dd>
      </div>
      <div className="col-span-2">
        <dt className="mb-1 text-zinc-500">Prices</dt>
        <dd className="flex flex-wrap gap-2">
          {item.sold_loose ? (
            <span className="rounded-md bg-zinc-100 px-2 py-1">
              Loose · <span className="font-medium">{loosePriceText(item)}</span>
            </span>
          ) : (
            item.pack_sizes.map((p) => (
              <span key={p.size} className="rounded-md bg-zinc-100 px-2 py-1">
                {packLabel(p.size)} · <span className="font-medium">{formatRupees(p.price_paise)}</span>
              </span>
            ))
          )}
        </dd>
      </div>
    </dl>
  )
}

function ItemSheet({ state, items, categories, isOwner, onClose, onSaved, onOpenItem }) {
  const [tab, setTab] = useState('details')
  const item = state?.item
  useEffect(() => setTab('details'), [item?.id])
  const editable = isOwner && !item?.merged_into
  return (
    <Sheet
      open={!!state}
      onClose={onClose}
      title={item ? item.name : 'New item'}
      footer={
        (!item || (editable && tab === 'details')) && (
          <>
            <Button variant="secondary" className="flex-1" onClick={onClose}>
              Cancel
            </Button>
            <Button className="flex-1" type="submit" form="item-form">
              {item ? 'Save changes' : 'Add item'}
            </Button>
          </>
        )
      }
    >
      {item && (
        <div className="mb-4">
          <Segmented options={[{ value: 'details', label: 'Details' }, { value: 'history', label: 'History' }]} value={tab} onChange={setTab} />
        </div>
      )}
      {item?.merged_into && <div className="mb-4"><Notice tone="warning">Merged into {item.merged_into_name}. Kept for history.</Notice></div>}
      {tab === 'history' && item ? (
        <History kind="item" id={item.id} />
      ) : editable || !item ? (
        <ItemForm key={item?.id || 'new'} item={item} items={items} categories={categories} onSaved={onSaved} onOpenItem={onOpenItem} />
      ) : (
        <ItemDetails item={item} />
      )}
    </Sheet>
  )
}

/** `#/items/<id>` opens that item's sheet. Alerts links use this. */
const readHashItemId = () => window.location.hash.match(/^#\/items\/([^/]+)/)?.[1] ?? null

export default function Items({ me }) {
  const isOwner = me.role === 'owner'
  const { data: items, error, upsert } = useItems()
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('active')
  const [sheet, setSheet] = useState(null)
  const [hashId, setHashId] = useState(readHashItemId)
  const openedFor = useRef(null)

  useEffect(() => {
    const onHash = () => setHashId(readHashItemId())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // Opens the item from #/items/<id> once. The ref stops a re-render after saving from reopening it.
  useEffect(() => {
    if (!hashId) openedFor.current = null
    const item = items?.find((i) => i.id === hashId)
    if (item && openedFor.current !== hashId) {
      openedFor.current = hashId
      setSheet({ item })
    }
  }, [hashId, items])
  const categories = useMemo(() => [...new Set((items || []).map((i) => i.category))].sort(), [items])
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    return (items || []).filter(
      (i) => (filter === 'all' || (filter === 'active') === i.active) && (!q || i.name.toLowerCase().includes(q) || i.category.toLowerCase().includes(q)),
    )
  }, [items, query, filter])

  if (error) return <Notice>{error}</Notice>
  if (!items) return <Spinner />

  return (
    <>
      <PageHeader
        title="Items"
        subtitle={`${items.filter((i) => i.active).length} active`}
        action={
          isOwner && (
            <Button onClick={() => setSheet({ item: null })}>
              <PlusIcon className="size-4" /> Add item
            </Button>
          )
        }
      />
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="flex-1">
          <SearchInput value={query} onChange={setQuery} placeholder="Search items or categories" />
        </div>
        <Segmented
          options={[{ value: 'active', label: 'Active' }, { value: 'inactive', label: 'Inactive' }, { value: 'all', label: 'All' }]}
          value={filter}
          onChange={setFilter}
        />
      </div>

      {visible.length === 0 ? (
        <EmptyState
          title={items.length ? 'No items match' : 'No items yet'}
          action={isOwner && !items.length && <Button onClick={() => setSheet({ item: null })}>Add your first item</Button>}
        >
          {items.length ? 'Try another search or filter.' : isOwner ? 'Add the sweets and namkeen you sell.' : 'The owner has not added items yet.'}
        </EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-100 overflow-hidden rounded-xl bg-white ring-1 ring-zinc-200">
          {visible.map((item) => (
            <li key={item.id}>
              <button onClick={() => setSheet({ item })} className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-zinc-50">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <p className="truncate font-medium">{item.name}</p>
                    {!item.active && <Badge>{item.merged_into ? 'Merged' : 'Inactive'}</Badge>}
                  </div>
                  <p className="mt-0.5 text-xs text-zinc-500">{item.category}</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {item.sold_loose ? (
                      <span className="rounded-md bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-800">Loose {loosePriceText(item)}</span>
                    ) : (
                      item.pack_sizes.map((p) => (
                        <span key={p.size} className="rounded-md bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-800">
                          {packLabel(p.size)} {formatRupees(p.price_paise)}
                        </span>
                      ))
                    )}
                  </div>
                </div>
                <ChevronIcon className="size-4 shrink-0 text-zinc-300" />
              </button>
            </li>
          ))}
        </ul>
      )}

      <ItemSheet
        state={sheet}
        items={items}
        categories={categories}
        isOwner={isOwner}
        onClose={() => setSheet(null)}
        onSaved={(saved) => {
          setSheet(null)
          upsert(saved)
        }}
        onOpenItem={(id) => setSheet({ item: items.find((i) => i.id === id) })}
      />
    </>
  )
}
