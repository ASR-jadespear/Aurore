const dateFormat = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Dhaka', month: 'short', day: 'numeric' })
const timeFormat = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Dhaka', hour: 'numeric', minute: '2-digit', hour12: true })

export function formatSlot(startsAt: string) {
  const date = new Date(startsAt)
  return `${dateFormat.format(date)} · ${timeFormat.format(date)}`
}
