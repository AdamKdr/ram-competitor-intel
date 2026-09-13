/* Competitor search dashboard.
   Talks to the FastAPI service in api.py. Everything rendered here comes
   from a live scrape — there is no fixture or demo data anywhere. */

'use strict';

const POLL_INTERVAL_MS = 1500;
const POLL_TIMEOUT_MS = 180000;

const state = {
  config: null,
  jobId: null,
  result: null,
  sort: { key: 'price', dir: 'asc' },
};

/* ---------------- helpers ---------------- */

const $ = (id) => document.getElementById(id);

function esc(value) {
  // Airline names and every other field come straight off a scraped web
  // page, so treat them as untrusted input.
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function money(amount, currency) {
  if (amount === null || amount === undefined) return '—';
  const formatted = Number(amount).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${formatted} ${esc(currency)}` : formatted;
}

function durationLabel(minutes) {
  if (minutes === null || minutes === undefined) return '—';
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h === 0) return `${m}m`;
  return m === 0 ? `${h}h` : `${h}h ${String(m).padStart(2, '0')}m`;
}

function timeCell(iso, nextDay) {
  if (!iso) return '<td class="cell-time">—</td>';
  const parts = iso.split('T');
  const suffix = nextDay ? '<span class="next-day">+1d</span>' : '';
  return `<td class="cell-time">${esc(parts[1] || parts[0])}${suffix}</td>`;
}

/* Baggage is stored as a count plus how it relates to the fare, because
   the two vary independently: "0 bags, not included" means you can still
   pay to add one, which is a different decision from "not allowed". */
const BAG_STATE = {
  included: { note: 'incl.', cls: 'is-included', title: 'Included in the fare' },
  not_included: { note: 'extra', cls: 'is-extra', title: 'Not included — available for a fee' },
  prohibited: { note: 'not allowed', cls: 'is-blocked', title: 'Not permitted on this fare' },
  unknown: { note: 'unknown', cls: 'is-unknown', title: 'Not published by the source' },
};

function bagCell(count, state) {
  const known = state && BAG_STATE[state];
  if (!known) return '<td class="cell-bag"><span class="bag-note is-unknown">—</span></td>';

  // "not allowed" is a state, not a quantity — showing "0 not allowed"
  // would read as if a bag count were available.
  if (state === 'prohibited') {
    return `<td class="cell-bag" title="${esc(known.title)}"><span class="bag-note ${known.cls}">${esc(known.note)}</span></td>`;
  }
  if (state === 'unknown' || count === null || count === undefined) {
    return `<td class="cell-bag" title="${esc(known.title)}"><span class="bag-note ${known.cls}">${esc(known.note)}</span></td>`;
  }

  const zero = count === 0 ? ' is-zero' : '';
  return `<td class="cell-bag" title="${esc(known.title)}">`
    + `<span class="bag-count${zero}">${esc(String(count))}</span>`
    + `<span class="bag-note ${known.cls}">${esc(known.note)}</span></td>`;
}

function showNotice(message, kind) {
  const el = $('notice');
  if (!message) {
    el.hidden = true;
    el.textContent = '';
    return;
  }
  el.hidden = false;
  el.className = `notice notice-${kind || 'info'}`;
  el.innerHTML = message;
}

function setLoading(isLoading, label) {
  const btn = $('searchBtn');
  btn.disabled = isLoading;
  btn.innerHTML = isLoading
    ? `<span class="spinner"></span>${esc(label || 'Searching…')}`
    : 'Search competitors';
}

/* ---------------- config ---------------- */

async function loadConfig() {
  try {
    const res = await fetch('/api/config');
    state.config = await res.json();
    const sources = (state.config.active_sources || []).join(', ');
    $('sourceBadge').textContent = sources || 'none configured';
    $('configNote').textContent = 'live scrape';

    const select = $('cabin');
    const cabins = state.config.cabins || [{ value: 'economy', label: 'Economy' }];
    select.innerHTML = cabins
      .map((c) => `<option value="${esc(c.value)}">${esc(c.label)}</option>`)
      .join('');
    select.value = state.config.cabin_default || 'economy';
  } catch {
    $('sourceBadge').textContent = 'offline';
    showNotice('Could not reach the API service. Is <code>uvicorn api:app</code> running?', 'error');
  }
}

/* ---------------- search ---------------- */

async function startSearch(event) {
  event.preventDefault();
  showNotice('');
  $('summary').hidden = true;
  $('results').hidden = true;
  $('emptyState').hidden = true;

  const payload = {
    origin: $('origin').value,
    destination: $('destination').value,
    date: $('flightDate').value,
    cabin: $('cabin').value || 'economy',
  };

  if (!payload.origin || !payload.destination || !payload.date) {
    showNotice('Enter an origin, a destination and a date.', 'warn');
    return;
  }

  setLoading(true);
  try {
    const res = await fetch('/api/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail || `Request failed (${res.status})`);
    }
    const accepted = await res.json();
    state.jobId = accepted.job_id;
    await pollUntilDone(accepted.job_id);
  } catch (err) {
    setLoading(false);
    showNotice(`Search failed: ${esc(err.message)}`, 'error');
  }
}

async function pollUntilDone(jobId) {
  const startedAt = Date.now();
  while (Date.now() - startedAt < POLL_TIMEOUT_MS) {
    const res = await fetch(`/api/search/${encodeURIComponent(jobId)}`);
    if (!res.ok) throw new Error(`Status check failed (${res.status})`);
    const job = await res.json();

    if (job.status === 'completed') {
      setLoading(false);
      state.result = job.result;
      render(job.result);
      return;
    }
    if (job.status === 'failed') {
      setLoading(false);
      showNotice(`Search failed: ${esc(job.error || 'unknown error')}`, 'error');
      return;
    }
    setLoading(true, 'Scraping Kayak…');
    await new Promise((r) => setTimeout(r, POLL_INTERVAL_MS));
  }
  setLoading(false);
  showNotice('The search is taking longer than expected. It may still be running — try again in a moment.', 'warn');
}

/* ---------------- render ---------------- */

function render(result) {
  renderSummary(result);

  const rows = result.competitors || [];
  if (rows.length === 0) {
    $('results').hidden = true;
    $('emptyState').hidden = false;
    $('emptyBody').textContent =
      'No competitor fares were returned for this route and date. The route may have no competing ' +
      'carriers, or the site layout may have changed.';
    return;
  }

  $('emptyState').hidden = true;
  $('results').hidden = false;
  renderTable(result);
}

function renderSummary(result) {
  const q = result.query;
  $('summary').hidden = false;
  $('kpiRoute').textContent = `${q.origin} → ${q.destination}`;
  // Cabin is a property of the search, not of any one fare, so it belongs
  // next to the route rather than repeated down the table.
  $('kpiDate').textContent = q.cabin_label ? `${q.flight_date} · ${q.cabin_label}` : q.flight_date;

  const ram = (result.ram_offers || [])[0] || null;
  const cheapest = (result.competitors || [])[0] || null;

  if (cheapest) {
    $('kpiCheapest').textContent = money(cheapest.price, cheapest.currency);
    $('kpiCheapestSub').textContent = `${cheapest.airline} · ${cheapest.stop_label}`;
  } else {
    $('kpiCheapest').textContent = '—';
    $('kpiCheapestSub').textContent = 'no competitors found';
  }

  const deltaEl = $('kpiDelta');
  const deltaSub = $('kpiDeltaSub');
  deltaEl.className = 'kpi-value';

  // Only ever compare within one currency — converting would invent a rate.
  const comparable =
    ram && cheapest && ram.price != null && cheapest.price != null && ram.currency === cheapest.currency;

  if (comparable) {
    const diff = cheapest.price - ram.price;
    const pct = ram.price !== 0 ? (diff / ram.price) * 100 : 0;
    const sign = diff < 0 ? '−' : '+';
    deltaEl.textContent = `${sign}${Math.abs(pct).toFixed(1)}%`;
    deltaEl.classList.add(diff < 0 ? 'is-under' : 'is-over');
    // The RAM baseline no longer has its own KPI card, so its value is
    // carried here instead of being dropped.
    deltaSub.textContent = `${sign}${money(Math.abs(diff), ram.currency)} vs your ${money(ram.price, ram.currency)}`;
  } else if (result.mixed_currency) {
    deltaEl.textContent = '—';
    deltaSub.textContent = 'mixed currencies — not comparable';
  } else {
    deltaEl.textContent = '—';
    deltaSub.textContent = 'need both fares to compare';
  }

  const notes = [];
  if (result.mixed_currency) {
    notes.push(`Mixed currencies returned (${result.currencies.join(', ')}) — prices are not compared across them.`);
  }
  if (result.failures && result.failures.length) {
    notes.push(`Source warnings: ${esc(result.failures.join('; '))}`);
  }
  showNotice(notes.join('<br>'), 'warn');
}

function renderTable(result) {
  const rows = sortRows(result.competitors, state.sort);
  const body = $('resultsBody');
  body.innerHTML = rows.map(rowHtml).join('');

  const stats = result.stats || {};
  $('resultsCount').textContent =
    `${rows.length} fare(s) · ${stats.raw_rows_scraped || 0} rows scraped from ${(result.sources || []).join(', ')}`;

  const unpriced = rows.filter((r) => r.price === null).length;
  const ramOffers = result.ram_offers || [];
  const ram = ramOffers[0] || null;
  const parts = [
    ram
      ? `${ramOffers.length} Royal Air Maroc fare(s) excluded as your own capacity (cheapest ${money(ram.price, ram.currency)}).`
      : `${ramOffers.length} Royal Air Maroc fare(s) found and excluded as your own capacity.`,
  ];
  if (unpriced) parts.push(`${unpriced} row(s) had no price on the page and are shown last.`);
  if (result.currencies && result.currencies.length) parts.push(`All prices in ${result.currencies.join(', ')}.`);
  const noBag = rows.filter((r) => !r.cabin_bag_state || r.cabin_bag_state === 'unknown').length;
  if (noBag) parts.push(`Baggage not published for ${noBag} fare(s).`);
  $('tableFoot').textContent = parts.join(' ');

  $('printMeta').textContent =
    `${result.query.origin}–${result.query.destination} · ${result.query.flight_date} · ` +
    `${result.query.cabin_label || ''} · sources: ${(result.sources || []).join(', ')} · ` +
    `generated ${new Date().toLocaleString()}`;

  document.querySelectorAll('.sortable').forEach((th) => {
    const isActive = th.dataset.sort === state.sort.key;
    const arrow = th.querySelector('.arrow');
    if (arrow) arrow.remove();
    if (isActive) {
      const span = document.createElement('span');
      span.className = 'arrow';
      span.textContent = state.sort.dir === 'asc' ? '▲' : '▼';
      th.appendChild(span);
    }
  });
}

function rowHtml(row) {
  const cabin = row.cabin_label
    ? `<span class="cell-cabin">${esc(row.cabin_label)}</span>`
    : '<span class="cell-empty">—</span>';

  const priceClass = row.price === null ? 'cell-price is-empty' : 'cell-price';
  const priceText = row.price === null ? 'no price' : money(row.price, row.currency);

  return `<tr>
    <td>${esc(row.airline)}</td>
    <td>${cabin}</td>
    ${timeCell(row.departure, false)}
    ${timeCell(row.arrival, row.arrival_next_day)}
    <td>${esc(row.stop_label)}</td>
    <td class="cell-time">${durationLabel(row.duration_minutes)}</td>
    ${bagCell(row.cabin_bag_count, row.cabin_bag_state)}
    ${bagCell(row.checked_bag_count, row.checked_bag_state)}
    <td class="${priceClass}">${priceText}</td>
  </tr>`;
}

function sortRows(rows, sort) {
  const factor = sort.dir === 'asc' ? 1 : -1;
  return [...rows].sort((a, b) => {
    const av = a[sort.key];
    const bv = b[sort.key];
    if (av === bv) return 0;
    // Nulls always sink, in both directions, so "cheapest first" never
    // puts a missing price above a real one.
    if (av === null || av === undefined) return 1;
    if (bv === null || bv === undefined) return -1;
    if (typeof av === 'string') return av.localeCompare(bv) * factor;
    return (av - bv) * factor;
  });
}

function onSortClick(event) {
  const th = event.target.closest('.sortable');
  if (!th) return;
  const key = th.dataset.sort;
  if (state.sort.key === key) {
    state.sort.dir = state.sort.dir === 'asc' ? 'desc' : 'asc';
  } else {
    state.sort = { key, dir: key === 'price' || key === 'stop_count' ? 'asc' : 'asc' };
  }
  if (state.result) renderTable(state.result);
}

/* ---------------- init ---------------- */

function init() {
  const dateInput = $('flightDate');
  const soon = new Date(Date.now() + 14 * 86400000);
  dateInput.value = soon.toISOString().slice(0, 10);
  dateInput.min = new Date().toISOString().slice(0, 10);

  $('searchForm').addEventListener('submit', startSearch);
  $('exportBtn').addEventListener('click', () => window.print());
  document.querySelector('#resultsTable thead').addEventListener('click', onSortClick);

  loadConfig();
}

document.addEventListener('DOMContentLoaded', init);
