// Dates as the page shows them. The server sends ISO dates (YYYY-MM-DD) and times (YYYY-MM-DDTHH:MM...).
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function dayMonth(y, m, d) {                     // '28 Nov', or null for a month that does not exist
  const name = MONTHS[Number(m) - 1];
  return name ? Number(d) + ' ' + name : null;
}

// '2026-11-28' -> '28 Nov'; anything else is shown as it is
export function shortDate(d) {
  const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(d || '');
  return (m && dayMonth(m[1], m[2], m[3])) || d || '';
}

// a message time: [short, full], e.g. ['28 Nov 14:05', '2026-11-28 14:05']
export function dateTime(ts) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(ts || '');
  const dm = m && dayMonth(m[1], m[2], m[3]);
  return dm ? [dm + ' ' + m[4], m[1] + '-' + m[2] + '-' + m[3] + ' ' + m[4]] : [ts || '', ts || ''];
}

// the last visit of a topic: '28 Nov at 14:05', or null
export function visitTime(ts) {
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d:\d\d)/.exec(ts || '');
  const dm = m && dayMonth(m[1], m[2], m[3]);
  return dm ? dm + ' at ' + m[4] : null;
}

// when an agent answered, for a sentence: 'at 14:05' today, 'on 27 Nov at 14:05' on another day
// (the server runs on this machine, so its local times and this page's "today" agree)
export function answerTime(ts) {
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d:\d\d)/.exec(ts || '');
  if (!m) return '';
  const now = new Date(), dm = dayMonth(m[1], m[2], m[3]);
  const today = now.getFullYear() === Number(m[1]) && now.getMonth() + 1 === Number(m[2]) && now.getDate() === Number(m[3]);
  return today || !dm ? 'at ' + m[4] : 'on ' + dm + ' at ' + m[4];
}

export function addDays(iso, n) {
  const d = new Date(iso + 'T12:00:00');
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}
