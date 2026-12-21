const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2, minimumFractionDigits: 0 })

export const formatRupees = (paise) => rupees.format(paise / 100)

/** "450" or "450.50" -> 45050. Returns null when the text is not a valid amount. */
export function toPaise(text) {
  const value = String(text).trim()
  if (!/^\d+(\.\d{1,2})?$/.test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  return Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
}

export const toRupeesText = (paise) => (paise % 100 === 0 ? String(paise / 100) : (paise / 100).toFixed(2))

const dateTime = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
export const formatDateTime = (iso) => dateTime.format(new Date(iso))

const clock = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit' })
export const formatTime = (iso) => clock.format(new Date(iso))

export const todayIST = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date())

const IST_OFFSET_MS = (5 * 60 + 30) * 60 * 1000
const DAY_MS = 24 * 60 * 60 * 1000

/** IST wall-clock date ("YYYY-MM-DD") and time ("HH:MM") to a UTC ISO string for the API. Null when invalid. */
export function istToUtcIso(date, time) {
  const ms = Date.parse(`${date}T${time}:00Z`)
  return Number.isNaN(ms) ? null : new Date(ms - IST_OFFSET_MS).toISOString()
}

/** A UTC ISO string as IST { date, time }. */
export function utcIsoToIst(iso) {
  const shifted = new Date(Date.parse(iso) + IST_OFFSET_MS).toISOString()
  return { date: shifted.slice(0, 10), time: shifted.slice(11, 16) }
}

/** Adds days to an IST date string. Used for expiry = arrival date + shelf life. */
export const addDays = (date, days) => new Date(Date.parse(`${date}T00:00:00Z`) + days * DAY_MS).toISOString().slice(0, 10)

/** "2026-12-09" -> "9 Dec 2026". */
const day = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' })
export const formatDay = (date) => day.format(new Date(`${date}T00:00:00Z`))

export const PAYMENT_LABELS = { on_delivery: 'Pay on delivery', credit: 'Credit', paid: 'Paid', unpaid: 'Unpaid' }
export const PAYMENT_MODE_LABELS = { cash: 'Cash', upi: 'UPI', card: 'Card' }
export const PACK_LABELS = { '250g': '250 g', '500g': '500 g', '1kg': '1 kg', '2kg': '2 kg', '5kg': '5 kg', piece: 'Piece', loose: 'By weight' }
/** Custom pack sizes such as "1.2kg" or "750g" are not in PACK_LABELS, so their unit gets a space. */
export const packLabel = (size) => PACK_LABELS[size] ?? size.replace(/(kg|g)$/, ' $1')
export const WASTE_REASON_LABELS = {
  damaged: 'Dropped/damaged',
  expired: 'Expired',
  spoiled: 'Spoiled',
  staff_error: 'Staff error',
  customer_return: 'Customer return',
  other: 'Other',
  count_difference: 'Stock count difference',
}
export const packWord = (n) => (n === 1 ? 'pack' : 'packs')

/** Grams as kg text without float maths: 3250 -> "3.25", 1000 -> "1". */
export function kgText(grams) {
  const frac = String(grams % 1000).padStart(3, '0').replace(/0+$/, '')
  return `${Math.floor(grams / 1000)}${frac ? `.${frac}` : ''}`
}

/** Quantity in its unit: "3 packs", "750 g" or "3.25 kg" for loose grams. Packs and grams are never added together. */
export function formatQty(quantity, packSize) {
  if (packSize !== 'loose') return `${quantity} ${packWord(quantity)}`
  return quantity < 1000 ? `${quantity} g` : `${kgText(quantity)} kg`
}

/** "1.2", "0.75", ".250", "2." (kg) -> whole grams. Null for text that is not a number, zero, or has more than 3 decimals. */
export function parseKg(text) {
  const m = /^(\d*)(?:\.(\d{0,3}))?$/.exec(String(text).trim())
  if (!m || m[1].length > 6 || (!m[1] && !m[2])) return null
  const grams = Number(m[1] || 0) * 1000 + Number((m[2] || '').padEnd(3, '0'))
  return grams > 0 ? grams : null
}

/** Integer division that returns the quotient and remainder, so the maths stays exact. */
const divide = (n, d) => {
  const r = n % d
  return { q: (n - r) / d, r }
}

/** Paise for grams at `price` paise per `perGrams` grams (1000 = per kg), rounded half up (the same rule as the server). */
export function paiseForGrams(grams, price, perGrams = 1000) {
  const { q, r } = divide(grams * price, perGrams)
  return q + (r >= 500 ? 1 : 0)
}

/** Whole grams that an amount buys at `price` paise per `perGrams` grams, rounded down so the shop never gives more than it charges for. */
export const gramsForPaise = (paise, price, perGrams = 1000) => divide(paise * perGrams, price).q

/** An item's any-weight price: { paise, grams }, or null when it is not sold by weight. Items saved before price_grams existed only have price_per_kg_paise, read as per 1000 g. */
export function loosePrice(item) {
  if (item.price_paise == null) return item.price_per_kg_paise == null ? null : { paise: item.price_per_kg_paise, grams: 1000 }
  return { paise: item.price_paise, grams: item.price_grams ?? 1000 }
}

/** Stock units an item is sold in: its pack sizes, then 'loose' when it has a weight price. */
export const sellSizes = (item) => [...item.pack_sizes.map((p) => p.size), ...(loosePrice(item) ? ['loose'] : [])]

/** "kg" for 1000 g, otherwise the weight, e.g. "750 g". */
export const perWeightText = (grams) => (grams === 1000 ? 'kg' : formatQty(grams, 'loose'))

/** "₹1,000 per 750 g" or "₹800 per kg". */
export const loosePriceText = (item) => {
  const { paise, grams } = loosePrice(item)
  return `${formatRupees(paise)} per ${perWeightText(grams)}`
}

/** "2026-12-09" -> "Wednesday 9 December 2026". */
const longDay = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
export const formatLongDay = (date) => longDay.format(new Date(`${date}T00:00:00Z`))

/** "2026-12-09" -> "Wed". */
const shortWeekday = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', weekday: 'short' })
export const formatWeekday = (date) => shortWeekday.format(new Date(`${date}T00:00:00Z`))

/** Tone class for a profit or loss amount. */
export const profitTone = (paise) => (paise < 0 ? 'text-red-600' : 'text-emerald-700')

/** Days left (negative once expired) as text: "Expired 1 day ago", "Expires tomorrow", "3 days left". */
export function expiryText(days) {
  if (days < 0) return `Expired ${-days} ${-days === 1 ? 'day' : 'days'} ago`
  if (days === 0) return 'Expires today'
  if (days === 1) return 'Expires tomorrow'
  return `${days} days left`
}
