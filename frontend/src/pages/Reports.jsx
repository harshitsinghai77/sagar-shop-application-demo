import { useState } from 'react'
import { BarChart, Line, Panel, StatCard } from '../components/ReportParts.jsx'
import { ChartSkeleton, Segmented, Field, Input, EmptyState, Notice, PageHeader } from '../components/ui.jsx'
import { addDays, formatDay, formatQty, formatRupees, formatWeekday, PAYMENT_MODE_LABELS, packWord, profitTone, todayIST, WASTE_REASON_LABELS } from '../lib/format.js'
import { PRESETS, presetRange, rangeProblem, useReport } from '../lib/reports.js'

const TOP_N = 5

const rangeText = ({ from, to }) => (from === to ? formatDay(from) : `${formatDay(from)} to ${formatDay(to)}`)

/** Summary row of the profit and loss block. Strong rows are the subtotals. */
function Row({ label, value, strong }) {
  return (
    <div className="flex justify-between gap-3 py-2.5">
      <dt className={strong ? 'font-semibold' : 'text-zinc-600'}>{label}</dt>
      <dd className={`tabular-nums ${strong ? 'font-semibold' : ''}`}>{formatRupees(value)}</dd>
    </div>
  )
}

/** Owner reports (PL-1 to PL-4, AN-1 to AN-5) for a preset or custom IST date range. */
export default function Reports() {
  const [today] = useState(todayIST)
  const [preset, setPreset] = useState('today')
  const [custom, setCustom] = useState(() => ({ from: addDays(today, -6), to: today }))
  const range = preset === 'custom' ? custom : presetRange(preset, today)
  const problem = rangeProblem(range.from, range.to)
  const report = useReport(problem ? '' : range.from, problem ? '' : range.to)
  const data = report.data

  return (
    <>
      <PageHeader title="Reports" subtitle={problem ? 'Pick a range below' : rangeText(range)} />

      <div className="mb-6 space-y-3">
        <div className="overflow-x-auto">
          <Segmented options={PRESETS} value={preset} onChange={setPreset} />
        </div>
        {preset === 'custom' && (
          <div className="grid max-w-md grid-cols-2 gap-3">
            <Field label="From">
              <Input type="date" name="from" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} />
            </Field>
            <Field label="To">
              <Input type="date" name="to" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} />
            </Field>
          </div>
        )}
      </div>

      {problem ? (
        <Notice>{problem}</Notice>
      ) : report.error ? (
        <Notice>{report.error}</Notice>
      ) : !data ? (
        <Panel title="Sales trend" subtitle="Sales charged per day">
          <ChartSkeleton />
        </Panel>
      ) : (
        <ReportBody data={data} range={range} />
      )}
    </>
  )
}

/** Sold and wasted quantities of one report row: grams for a loose item (unit g), packs otherwise. */
const soldOf = (row) => (row.unit === 'g' ? formatQty(row.grams_sold, 'loose') : `${row.packs_sold} ${packWord(row.packs_sold)}`)
const wastedOf = (row) => (row.unit === 'g' ? formatQty(row.wastage_grams, 'loose') : `${row.wastage_packs} ${packWord(row.wastage_packs)}`)

function ReportBody({ data, range }) {
  const s = data.summary
  const sold = data.items.filter((i) => i.packs_sold > 0 || i.grams_sold > 0)
  const topItems = sold.slice(0, TOP_N)
  const lowestItems = sold.slice(TOP_N).slice(-TOP_N).reverse()
  const wasted = data.items.filter((i) => i.wastage_packs > 0 || i.wastage_grams > 0).sort((a, b) => b.wastage_paise - a.wastage_paise).slice(0, TOP_N)
  const reasons = Object.entries(data.wastage_by_reason).sort(([, a], [, b]) => b.loss_paise - a.loss_paise)
  const vendors = data.vendors.filter((v) => v.packs_bought || v.wastage_packs || v.complaints).sort((a, b) => b.packs_bought - a.packs_bought)
  const discounted = data.discounts.by_item.slice(0, TOP_N)

  // A long range has too many days to label each one, so the label steps through them.
  const days = data.by_day.length
  const labelEvery = Math.ceil(days / 7)
  const bars = data.by_day.map((d, i) => ({
    key: d.date,
    label: days <= 7 ? formatWeekday(d.date) : i % labelEvery === 0 ? String(Number(d.date.slice(8))) : '',
    value: d.sales_paise,
    title: `${formatDay(d.date)}: ${formatRupees(d.sales_paise)}, ${d.sale_count} ${d.sale_count === 1 ? 'sale' : 'sales'}`,
  }))

  return (
    <div className="space-y-6">
      <Panel title="Profit and loss" subtitle={`${s.sale_count} ${s.sale_count === 1 ? 'sale' : 'sales'}, ${s.packs_sold} ${packWord(s.packs_sold)} sold${s.grams_sold ? `, ${formatQty(s.grams_sold, 'loose')} loose sold` : ''}`}>
        <p className="text-sm text-zinc-500">Net profit</p>
        <p className={`text-3xl font-semibold tabular-nums sm:text-4xl ${profitTone(s.net_profit_paise)}`}>{formatRupees(s.net_profit_paise)}</p>
        <dl className="mt-4 divide-y divide-zinc-100 text-sm">
          <Row label="Sales" value={s.sales_paise} />
          <Row label="Less cost of goods" value={s.cogs_paise} />
          <Row label="Gross profit" value={s.gross_profit_paise} strong />
          <Row label="Less wastage loss" value={s.wastage_paise} />
          <Row label="Net profit" value={s.net_profit_paise} strong />
        </dl>
        <p className="mt-3 text-xs text-zinc-500">Discounts given {formatRupees(s.discount_paise)}. These are already off sales, not an extra cost.</p>
      </Panel>

      <Panel title="Sales trend" subtitle="Sales charged per day">
        {s.sale_count === 0 ? (
          <EmptyState title="No sales in this range">Pick another range to see sales.</EmptyState>
        ) : (
          <>
            <BarChart bars={bars} label={`Sales per day, ${rangeText(range)}`} />
            <dl className="mt-4 grid grid-cols-3 gap-2">
              {Object.entries(PAYMENT_MODE_LABELS).map(([mode, label]) => (
                <div key={mode} className="rounded-lg bg-zinc-50 p-3">
                  <dt className="text-xs text-zinc-500">{label}</dt>
                  <dd className="mt-0.5 truncate font-semibold tabular-nums">{formatRupees(data.by_mode[mode] ?? 0)}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
      </Panel>

      <div className="grid gap-6 md:grid-cols-2">
        <Panel title="Top items" subtitle="Most sales in this range">
          {topItems.length === 0 ? (
            <EmptyState title="Nothing sold">No item was sold in this range.</EmptyState>
          ) : (
            <ul className="divide-y divide-zinc-100">
              {topItems.map((item) => (
                <Line key={item.item_id} label={item.item_name} sub={`${soldOf(item)} sold, profit ${formatRupees(item.profit_paise)}`} value={formatRupees(item.sales_paise)} />
              ))}
            </ul>
          )}
        </Panel>

        <Panel title="Lowest items" subtitle="Least sales among items sold">
          {lowestItems.length === 0 ? (
            <EmptyState title="Nothing to compare">Every item sold here is already in the top list.</EmptyState>
          ) : (
            <ul className="divide-y divide-zinc-100">
              {lowestItems.map((item) => (
                <Line key={item.item_id} label={item.item_name} sub={`${soldOf(item)} sold, profit ${formatRupees(item.profit_paise)}`} value={formatRupees(item.sales_paise)} tone={profitTone(item.profit_paise)} />
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        <Panel title="Wastage by reason" subtitle={`Loss ${formatRupees(s.wastage_paise)}`}>
          {reasons.length === 0 ? (
            <EmptyState title="No wastage">Nothing was wasted in this range.</EmptyState>
          ) : (
            <ul className="divide-y divide-zinc-100">
              {reasons.map(([reason, r]) => (
                <Line key={reason} label={WASTE_REASON_LABELS[reason] ?? reason} sub={[formatQty(r.packs, 'pack'), r.grams ? formatQty(r.grams, 'loose') : ''].filter(Boolean).join(' · ')} value={formatRupees(r.loss_paise)} />
              ))}
            </ul>
          )}
        </Panel>

        <Panel title="Most wasted items" subtitle="By wastage loss">
          {wasted.length === 0 ? (
            <EmptyState title="No wasted items">No item was wasted in this range.</EmptyState>
          ) : (
            <ul className="divide-y divide-zinc-100">
              {wasted.map((item) => (
                <Line key={item.item_id} label={item.item_name} sub={`${wastedOf(item)} wasted`} value={formatRupees(item.wastage_paise)} />
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel title="Vendors" subtitle="Buys, wastage and complaints per vendor">
        {vendors.length === 0 ? (
          <EmptyState title="No vendor activity">No buys, wastage or complaints in this range.</EmptyState>
        ) : (
          <div className="-mx-5 overflow-x-auto px-5">
            <table className="w-full min-w-[26rem] text-sm">
              <thead className="text-left text-xs font-medium text-zinc-500">
                <tr className="border-b border-zinc-100">
                  <th className="py-2 pr-3 font-medium">Vendor</th>
                  <th className="py-2 px-3 text-right font-medium">Bought</th>
                  <th className="py-2 px-3 text-right font-medium">Wasted</th>
                  <th className="py-2 px-3 text-right font-medium">Waste %</th>
                  <th className="py-2 pl-3 text-right font-medium">Complaints</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {vendors.map((v) => (
                  <tr key={v.vendor_id}>
                    <td className="py-2.5 pr-3 font-medium">{v.vendor_name}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{v.packs_bought}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{v.wastage_packs}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{v.wastage_pct}%</td>
                    <td className="py-2.5 pl-3 text-right tabular-nums">{v.complaints}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel title="Discounts" subtitle="Price cuts and whole-bill discounts">
        {data.discounts.count === 0 && data.discounts.bill_count === 0 ? (
          <EmptyState title="No discounts">Nothing was sold below the standard price or with a bill discount in this range.</EmptyState>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-3">
              <StatCard label="Discounted sales" value={data.discounts.count} />
              <StatCard label="Total discount" value={formatRupees(data.discounts.total_paise)} />
            </div>
            <ul className="mt-4 divide-y divide-zinc-100">
              {discounted.map((item) => (
                <Line key={item.item_id} label={item.item_name} sub={`${item.lines} ${item.lines === 1 ? 'sale line' : 'sale lines'}`} value={formatRupees(item.discount_paise)} />
              ))}
              {data.discounts.bill_count > 0 && (
                <Line label="Whole-bill discounts" sub={`${data.discounts.bill_count} ${data.discounts.bill_count === 1 ? 'sale' : 'sales'}`} value={formatRupees(data.discounts.bill_paise)} />
              )}
            </ul>
          </>
        )}
      </Panel>
    </div>
  )
}
