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

export const todayIST = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date())

export const PACK_LABELS = { '250g': '250 g', '500g': '500 g', '1kg': '1 kg', '2kg': '2 kg', '5kg': '5 kg', piece: 'Piece' }
