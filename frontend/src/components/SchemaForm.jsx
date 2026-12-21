/**
 * Renders a form from a JSON definition in src/forms/*.json.
 * Field types: text, textarea, integer, phone, boolean, select, prices (pack sizes, custom weights and an any-weight price),
 * lookup (type-ahead over existing values; the page supplies options via the lookups prop).
 * To add a field, add it to the JSON. The backend must also accept the new key
 * (backend/items.py or backend/vendors.py), since it only stores fields it validates.
 */
import { useState } from 'react'
import Combobox from './Combobox.jsx'
import { ChevronIcon, XIcon } from './icons.jsx'
import { Button, Field, Input, Select, Textarea, Toggle } from './ui.jsx'
import { formatQty, kgText, loosePrice, parseKg, toPaise, toRupeesText } from '../lib/format.js'

export const PHONE = /^\+?[0-9 ]{7,15}$/
const MAX_CUSTOM_GRAMS = 50_000 // custom pack weight, 50 kg (server limit)

/** Grams from a pack label such as "750g" or "1.2kg". Null for a label that is not a weight. */
const gramsOfLabel = (size) => (size.endsWith('kg') ? parseKg(size.slice(0, -2)) : Number(size.slice(0, -1)))

/** Form state from a saved record (or defaults for a new one). Numbers and money are kept as text while editing. */
export function initialValues(schema, record) {
  return Object.fromEntries(
    schema.fields.map((field) => {
      const value = record ? record[field.key] : field.default
      switch (field.type) {
        case 'boolean':
          return [field.key, value ?? false]
        case 'integer':
          return [field.key, value === undefined || value === null ? '' : String(value)]
        case 'prices': {
          // fixed: price text per listed size. custom: weights typed by the user, each with its price text. weight: the any-weight price text and its kg text.
          const fixed = Object.fromEntries(field.options.map((o) => [o.value, '']))
          const custom = []
          for (const p of value || []) {
            if (Object.hasOwn(fixed, p.size)) fixed[p.size] = toRupeesText(p.price_paise)
            else custom.push({ key: String(p.weight_g ?? gramsOfLabel(p.size)), grams: p.weight_g ?? gramsOfLabel(p.size), price: toRupeesText(p.price_paise) })
          }
          const weight = record && loosePrice(record)
          const anyWeight = weight ? { price: toRupeesText(weight.paise), kg: kgText(weight.grams) } : { price: '', kg: '1' }
          return [field.key, { fixed, custom, weight: anyWeight }]
        }
        default:
          return [field.key, value ?? '']
      }
    }),
  )
}

/** Validate form state and convert it to the API body. Returns { body, errors }. */
export function toBody(schema, values, { isEdit }) {
  const body = {}
  const errors = {}
  for (const field of schema.fields) {
    if (field.edit_only && !isEdit) continue
    if (sectionOf(schema, field)?.edit_only && !isEdit) continue
    const value = values[field.key]
    const empty = typeof value === 'string' && !value.trim()
    switch (field.type) {
      case 'boolean':
        body[field.key] = value
        break
      case 'integer': {
        if (empty) {
          if (field.required) errors[field.key] = 'Required'
          else if (field.default !== undefined) body[field.key] = field.default
          break
        }
        const n = Number(value)
        if (!/^\d+$/.test(value.trim())) errors[field.key] = 'Whole number'
        else if ((field.min !== undefined && n < field.min) || (field.max !== undefined && n > field.max)) errors[field.key] = `Between ${field.min ?? 0} and ${field.max}`
        else body[field.key] = n
        break
      }
      case 'prices': {
        const packs = []
        for (const option of field.options) {
          const text = value.fixed[option.value].trim()
          if (!text) continue
          const paise = toPaise(text)
          if (!paise) errors[`${field.key}.${option.value}`] = 'Invalid price'
          else packs.push({ size: option.value, price_paise: paise })
        }
        for (const custom of value.custom) {
          const paise = toPaise(custom.price)
          if (!paise) errors[`${field.key}.${custom.key}`] = 'Invalid price'
          else packs.push({ weight_g: custom.grams, price_paise: paise })
        }
        // A blank any-weight price means the item is not sold by weight, so price_paise and price_grams are only sent when it is filled.
        const anyWeight = value.weight.price.trim()
        const grams = parseKg(value.weight.kg)
        if (anyWeight && !toPaise(anyWeight)) errors[`${field.key}.weight`] = 'Invalid price'
        else if (anyWeight && !grams) errors[`${field.key}.weight`] = 'Enter a weight in kg, like 1'
        else if (anyWeight) Object.assign(body, { price_paise: toPaise(anyWeight), price_grams: grams })
        const hasErrors = Object.keys(errors).some((k) => k.startsWith(`${field.key}.`))
        if (field.required && !packs.length && !anyWeight && !hasErrors) errors[field.key] = 'Add a pack price or a price for any weight.'
        body[field.key] = packs
        break
      }
      case 'phone':
        if (!empty && !PHONE.test(value.trim())) errors[field.key] = 'Enter a phone number'
        else body[field.key] = value.trim()
        break
      default:
        if (empty && field.required) errors[field.key] = 'Required'
        else if (field.max_length && value.length > field.max_length) errors[field.key] = `At most ${field.max_length} characters`
        else body[field.key] = value.trim()
    }
  }
  return { body, errors }
}

function sectionOf(schema, field) {
  return schema.sections?.find((s) => s.id === field.section)
}

const WIDTHS = { full: 'col-span-6', half: 'col-span-3', third: 'col-span-2' }

function PriceRow({ label, value, onChange, error, onRemove }) {
  return (
    <div className="px-3 py-2">
      <div className="flex items-center gap-3">
        <span className="w-20 text-sm text-zinc-700">{label}</span>
        <div className="relative flex-1">
          <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-sm text-zinc-400">₹</span>
          <Input
            name={`price ${label}`}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            inputMode="decimal"
            placeholder="—"
            className="pl-7"
            aria-invalid={!!error || undefined}
            aria-label={`Price for ${label}`}
          />
        </div>
        {onRemove && (
          <button type="button" onClick={onRemove} aria-label={`Remove ${label}`} className="rounded-lg p-2 text-zinc-500 hover:bg-zinc-100">
            <XIcon className="size-4" />
          </button>
        )}
      </div>
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
    </div>
  )
}

/** Adds a pack weight typed in kg (for example 1.2 or 0.75). Sizes already listed are refused. */
function CustomWeightAdder({ taken, onAdd }) {
  const [kg, setKg] = useState('')
  const [price, setPrice] = useState('')
  const [problem, setProblem] = useState('')

  function add() {
    const grams = parseKg(kg)
    if (!grams || grams > MAX_CUSTOM_GRAMS) return setProblem('Enter a weight in kg above 0 and up to 50, with up to 3 decimals')
    if (taken.includes(grams)) return setProblem('That weight is already listed')
    if (!toPaise(price)) return setProblem('Enter a price, like 150')
    onAdd({ key: String(grams), grams, price })
    setKg('')
    setPrice('')
    setProblem('')
  }

  return (
    <div className="space-y-2 px-3 py-3">
      <p className="text-sm text-zinc-700">Custom weight</p>
      <div className="flex flex-wrap gap-2">
        <Input
          name="custom_kg"
          value={kg}
          onChange={(e) => setKg(e.target.value)}
          inputMode="decimal"
          placeholder="kg, e.g. 1.2"
          className="min-w-0 flex-1"
          aria-label="Custom weight in kg"
          onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), add())}
        />
        <div className="relative min-w-0 flex-1">
          <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-sm text-zinc-400">₹</span>
          <Input
            name="custom_price"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            inputMode="decimal"
            placeholder="Price"
            className="pl-7"
            aria-label="Price for custom weight"
            onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), add())}
          />
        </div>
        <Button type="button" size="sm" variant="secondary" onClick={add}>
          Add weight
        </Button>
      </div>
      {problem && (
        <p role="alert" className="text-xs text-red-600">
          {problem}
        </p>
      )}
    </div>
  )
}

/** SELL-8: one price for any weight, like 1,000 for 750 g. A blank price means the item is not sold by weight. */
function WeightRow({ value, onChange, error }) {
  return (
    <div className="px-3 py-2">
      <div className="flex items-center gap-2">
        <span className="w-20 text-sm text-zinc-700">Any weight</span>
        <div className="relative flex-1">
          <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-sm text-zinc-400">₹</span>
          <Input
            name="weight_price"
            value={value.price}
            onChange={(e) => onChange({ ...value, price: e.target.value })}
            inputMode="decimal"
            placeholder="Price"
            className="pl-7"
            aria-invalid={!!error || undefined}
            aria-label="Price for any weight"
          />
        </div>
        <span className="text-sm text-zinc-500">for</span>
        <div className="relative w-24">
          <Input
            name="weight_kg"
            value={value.kg}
            onChange={(e) => onChange({ ...value, kg: e.target.value })}
            inputMode="decimal"
            className="pr-9 text-right"
            aria-label="Weight in kg"
          />
          <span className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-sm text-zinc-400">kg</span>
        </div>
      </div>
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
    </div>
  )
}

/** Pack sizes: fixed sizes with a price field each, then custom weights the user added, then the any-weight price. Fixed sizes come from the field's options. */
function PackPrices({ field, value, onChange, errors, error }) {
  const fixedGrams = field.options.map((o) => gramsOfLabel(o.value)).filter(Number.isInteger)
  const taken = [...fixedGrams, ...value.custom.map((c) => c.grams)]
  return (
    <>
      <div className="divide-y divide-zinc-100 rounded-lg ring-1 ring-zinc-200">
        {field.options.map((o) => (
          <PriceRow
            key={o.value}
            label={o.label}
            value={value.fixed[o.value]}
            error={errors[`${field.key}.${o.value}`]}
            onChange={(text) => onChange({ ...value, fixed: { ...value.fixed, [o.value]: text } })}
          />
        ))}
        {value.custom.map((c) => (
          <PriceRow
            key={c.key}
            label={formatQty(c.grams, 'loose')}
            value={c.price}
            error={errors[`${field.key}.${c.key}`]}
            onChange={(price) => onChange({ ...value, custom: value.custom.map((x) => (x.key === c.key ? { ...x, price } : x)) })}
            onRemove={() => onChange({ ...value, custom: value.custom.filter((x) => x.key !== c.key) })}
          />
        ))}
        <CustomWeightAdder taken={taken} onAdd={(row) => onChange({ ...value, custom: [...value.custom, row] })} />
        <WeightRow value={value.weight} onChange={(weight) => onChange({ ...value, weight })} error={errors[`${field.key}.weight`]} />
      </div>
      {error && <p className="mt-1.5 text-sm text-red-600">{error}</p>}
    </>
  )
}

function FieldInput({ field, value, onChange, error, errors, lookup, autoFocus }) {
  switch (field.type) {
    case 'boolean':
      return (
        <div className="col-span-6">
          <Toggle name={field.key} label={field.label} description={field.hint} checked={value} onChange={onChange} />
        </div>
      )
    case 'prices':
      return (
        <div className="col-span-6">
          <PackPrices field={field} value={value} onChange={onChange} errors={errors} error={error} />
        </div>
      )
    default: {
      const common = { name: field.key, value, onChange: (e) => onChange(e.target.value), placeholder: field.placeholder, autoFocus, 'aria-invalid': !!error || undefined }
      let control
      if (field.type === 'lookup')
        control = (
          <Combobox
            name={field.key}
            value={value}
            onChange={onChange}
            options={lookup?.options || []}
            onSelect={(option) => (lookup?.onSelect ? lookup.onSelect(option) : onChange(option.label))}
            createLabel={lookup?.createLabel}
            placeholder={field.placeholder}
            autoFocus={autoFocus}
            invalid={!!error || !!lookup?.invalid}
          />
        )
      else if (field.type === 'textarea') control = <Textarea rows={2} {...common} />
      else if (field.type === 'select')
        control = (
          <Select {...common}>
            <option value="">Choose…</option>
            {field.options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        )
      else {
        const inputMode = { integer: 'numeric', phone: 'tel' }[field.type]
        control = <Input {...common} inputMode={inputMode} type={field.type === 'phone' ? 'tel' : 'text'} />
      }
      return (
        <Field label={field.label} hint={field.hint} error={error} className={WIDTHS[field.width || 'full']}>
          {control}
          {lookup?.note}
        </Field>
      )
    }
  }
}

export default function SchemaForm({ schema, values, onChange, errors = {}, isEdit, lookups = {} }) {
  const sections = schema.sections || [{ id: undefined }]
  let focused = false
  return (
    <div className="space-y-6">
      {sections
        .filter((section) => isEdit || !section.edit_only)
        .map((section) => {
          const fields = schema.fields.filter((f) => f.section === section.id && (isEdit || !f.edit_only))
          if (!fields.length) return null
          const grid = (
            <div className="grid grid-cols-6 gap-3">
              {fields.map((field) => {
                const autoFocus = !isEdit && !focused && field.type !== 'boolean'
                if (autoFocus) focused = true
                return (
                  <FieldInput
                    key={field.key}
                    field={field}
                    value={values[field.key]}
                    onChange={(value) => onChange({ ...values, [field.key]: value })}
                    error={errors[field.key]}
                    errors={errors}
                    lookup={lookups[field.key]}
                    autoFocus={autoFocus}
                  />
                )
              })}
            </div>
          )
          if (section.collapsed)
            return (
              <details key={section.id} className="group rounded-lg ring-1 ring-zinc-200" open={fields.some((f) => errors[f.key])}>
                <summary className="flex cursor-pointer list-none items-center justify-between px-3 py-3 text-sm font-medium text-zinc-700">
                  {section.label}
                  <ChevronIcon className="size-4 text-zinc-400 transition group-open:rotate-90" />
                </summary>
                <div className="px-3 pb-3">{grid}</div>
              </details>
            )
          return (
            <section key={section.id || 'default'}>
              {section.label && <h3 className="text-sm font-medium text-zinc-700">{section.label}</h3>}
              {section.hint && <p className="mb-2 text-xs text-zinc-500">{section.hint}</p>}
              {grid}
            </section>
          )
        })}
    </div>
  )
}
