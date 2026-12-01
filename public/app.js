// PartsCarFinder frontend
const $ = (id) => document.getElementById(id);

let lastResults = [];

// ---------- vehicle presets ----------
// clq = Craigslist query (supports CL's OR syntax); q = plain query for
// OfferUp / FB / eBay links. Series I vs II is decided per listing, not per
// preset — they get distinct badges and their own filter chips.
const PRESETS = {
  disco: { q: 'land rover discovery', clq: 'rover (discovery|disco)' },
  rrc: { q: 'range rover classic', clq: 'range rover (classic|county)' },
  tdi: { q: 'land rover tdi', clq: 'rover (tdi|rhd)' },
  defender: { q: 'land rover defender', clq: 'defender (rover|90|110|130|tdi)' },
  custom: null,
};

// ---------- Discovery generation detection ----------
// US Disco 1 ("Series I") = 1994–1998; a US "1999 Discovery" is almost always
// a Series II (VIN: SALJ = D1, SALT = D2). D2 reused SD/SE/LE trim names, so
// only SE7/LSE/XD/50th prove a D1 — plus SD on a 1999: Land Rover sold an interim
// Discovery SD (Series I) until the Series II arrived mid-MY1999.
// Discovery Sport (2015+) & Disco 3/4/5 = noise.
function detectGen(t) {
  const yearMatch = t.match(/\b(19[89]\d|20[0-2]\d)\b/);
  const year = yearMatch ? parseInt(yearMatch[1], 10) : null;
  const isDisco = /\b(discovery|discover|disco|d1)\b/.test(t);
  if (!isDisco) return { gen: 'notdisco', year };
  if (/\bsport\b/.test(t)) return { gen: 'sport', year };
  const saysD2 = /\b(series ii|series 2|discovery ii|discovery 2|disco 2|disco ii|d2|td5|4\.6)\b/.test(t);
  const saysD1 =
    (/\b(series i|series 1|discovery i|discovery 1|disco 1|disco i|d1|se7|lse|xd|50th|3\.9|14cux)\b/.test(t) ||
      (year === 1999 && /\bsd\b/.test(t))) &&
    !saysD2;
  if (saysD2) return { gen: 'd2', year, explicit: true };
  if (saysD1) return { gen: 'd1', year, explicit: true };
  if (year) {
    if (year >= 1994 && year <= 1998) return { gen: 'd1', year };
    if (year === 1999) return { gen: 'd2', year, splitYear: true };
    if (year >= 2000 && year <= 2004) return { gen: 'd2', year };
    if (year >= 2005) return { gen: 'newer', year };
    if (year >= 1989 && year <= 1993) return { gen: 'gray', year };
  }
  return { gen: 'unknown', year };
}

// ---------- classic Defender detection ----------
// Classic = 1983–2016 (Ninety/One Ten until 1990). '94–'98 is the 300Tdi era:
// same chassis, body, R380 and LT230 as a 1995 D90 300Tdi, and the US-spec
// NAS 90/110s (V8) share all of it bar the engine. The 2020+ Defender is noise.
const LR_CONTEXT = /\b(land ?rover|rover|discovery|d90|d110|d130|ninety|one ten|[23]00 ?tdi|tdi|td5|nas)\b|\bdefender (90|110|130)\b/;
const NEW_DEFENDER = /\b(x dynamic|p300|p400|p400e|p500|p525|mhev|first edition|carpathian|octa|trek|outbound|l663|click (and|n) hook|partition|key fob|air susp(ension)?)\b/;
// Undated Defender *parts* for sale in the US are nearly all for the 2020+
// truck, so a parts listing has to name something classic to stay in view.
const CLASSIC_TELL = /\b(classic|nas|tdi|[23]00 ?tdi|td5|puma|tdci|lt230|r380|lt77|ninety|one ten|county|heritage|galvani[sz]ed|bulkhead|soft ?top|safari|rhd|3\.9|station wagon|pick ?up|hi ?cap|wolf)\b/;
const DEFENDER_ERAS = [
  // [from, to, cls, label]
  [1983, 1989, 's2', 'Ninety / One Ten (’83–’90)'],
  [1990, 1993, 's2', '200Tdi era (’90–’94)'],
  [1994, 1998, 's1', '🏆 ’94–’98 — your era'],
  [1999, 2006, 's2', 'Td5 era (’99–’06)'],
  [2007, 2016, 's2', 'Puma era (’07–’16)'],
];

function classifyDefender(t, isPart) {
  const yearM = t.match(/\b(19[4-9]\d|20[0-2]\d)\b/);
  const year = yearM ? +yearM[1] : null;
  const isDefender = /\b(defender|d90|d110|d130)\b/.test(t) || /\bland ?rover (90|110|130)\b/.test(t);
  // bare "Defender" needs backing (Can-Am UTVs, phone cases) — a classic detail counts
  if (/\b(can ?am|otterbox|brp|polaris)\b/.test(t) || !(LR_CONTEXT.test(t) || (isDefender && CLASSIC_TELL.test(t))))
    return { cls: 'other', label: '🚫 not a Land Rover' };
  if (!isDefender) {
    if (/\b300 ?tdi\b/.test(t)) return { cls: 'maybe', label: '❓ 300Tdi donor?' };
    if (/\bseries (i{1,3}a?|[123]a?)\b/.test(t)) return { cls: 'other', label: '🚫 Series LR (pre-Defender)' };
    if (!LR_MODELS.test(t)) return { cls: 'maybe', label: '❓ Land Rover, model not in title' };
    return { cls: 'other', label: '🚫 not a Defender' };
  }
  if ((year && year >= 2017) || (!year && NEW_DEFENDER.test(t)))
    return { cls: 'other', label: '🚫 new Defender (2020+)' };
  if (!year && isPart && !CLASSIC_TELL.test(t))
    return { cls: 'other', label: '🚫 likely a new-Defender part' };
  // an engine named in the title beats the year
  if (/\b300 ?tdi\b/.test(t) || (/\btdi\b/.test(t) && year >= 1994 && year <= 1998))
    return { cls: 's1', label: '🏆 300Tdi — same engine' };
  if (/\bnas\b/.test(t)) return { cls: 's1', label: '🏆 NAS (US-spec ’93–’97)' };
  if (/\b200 ?tdi\b/.test(t)) return { cls: 's2', label: '200Tdi' };
  if (/\btd5\b/.test(t)) return { cls: 's2', label: 'Td5' };
  if (/\b(puma|tdci)\b/.test(t)) return { cls: 's2', label: 'Puma (TDCi)' };
  const era = year && DEFENDER_ERAS.find(([from, to]) => year >= from && year <= to);
  if (era) return { cls: era[2], label: era[3] };
  if (/\btdi\b/.test(t)) return { cls: 'maybe', label: '❓ Tdi Defender — 200 or 300?' };
  if (isPart) return { cls: 'maybe', label: '❓ classic Defender part' };
  return { cls: 'maybe', label: '❓ Defender, year not in title' };
}

// On a Discovery search, listings that name another model (Evoque, Defender…)
// or aren't a Land Rover at all (CL matched words in the body) are noise.
// Terse "2004 Land Rover" titles stay visible — the Disco match was in the body.
let searchKind = 'disco'; // 'disco' | 'defender' | 'any' (not a Land Rover) | null — from the last search
const LR_MODELS = /\b(range rover|evoque|velar|defender|discovery|disco|freelander|lr2|lr3|lr4)\b/;

// Land Rovers keep their own badges; every other car uses the server's match
// ('yes' | 'maybe' | 'no') and donor flag.
function kindOf(query, vehicle) {
  if (vehicle && vehicle.make !== 'LAND ROVER') return 'any';
  if (/\b(discovery|disco|d1)\b/i.test(query)) return 'disco';
  if (/\b(defender|d90|d110|d130)\b/i.test(query)) return 'defender';
  return null;
}

// Filter-chip wording follows the search: Series I/II for Discos, eras for Defenders.
const CHIP_LABELS = {
  disco: { fS1: '🏆 Series I (D1 — rare)', fS2: 'Series II (D2)', fOther: '🚫 Sport / noise' },
  defender: { fS1: '🏆 ’94–’98 / 300Tdi / NAS', fS2: 'Other classic Defenders', fOther: '🚫 new Defender / noise' },
};
CHIP_LABELS.any = { fS1: '🔩 Parts car / in a yard', fS2: 'Other listings for this car', fOther: '🚫 different car / noise' };
function setChipLabels(kind) {
  const labels = CHIP_LABELS[kind] || CHIP_LABELS.disco;
  for (const [id, text] of Object.entries(labels)) $(id + 'Label').textContent = text;
}

// Series I gets the gold badge — D1s are far rarer than D2s and deserve to
// jump off the page. cls values: s1 | s2 | maybe | other.
function classifyAny(r) {
  const part = r.category === 'auto parts';
  if (r.match === 'no') return { cls: 'other', label: '🚫 different car' };
  if (r.match === 'maybe') return { cls: 'maybe', label: part ? '❓ part — check fit' : '❓ check the model' };
  if (r.category === 'in yard now') return { cls: 's1', label: '🔩 IN A YARD' };
  if (r.donor) return { cls: 's1', label: part ? '🔩 PARTING OUT' : '🔩 PARTS CAR' };
  return { cls: 's2', label: part ? 'Part' : 'For sale' };
}

function classify(r) {
  if (searchKind === 'any') return classifyAny(r);
  return classifyRover(r.title, r.category);
}

function classifyRover(title, category = '') {
  const t = ' ' + title.toLowerCase().replace(/[^a-z0-9.]+/g, ' ') + ' ';
  if (searchKind === 'defender') return classifyDefender(t, category === 'auto parts');
  const d = detectGen(t);
  switch (d.gen) {
    case 'd1':
      return { cls: 's1', label: '🏆 SERIES I (D1)' };
    case 'd2':
      return {
        cls: 's2',
        label: d.splitYear ? 'Series II — ’99, verify VIN' : 'Series II (D2)',
      };
    case 'sport':
      return { cls: 'other', label: '🚫 Disco Sport' };
    case 'newer':
      return { cls: 'other', label: '🚫 newer Disco' };
    case 'gray':
      return { cls: 'maybe', label: '❓ gray-market Disco?' };
    case 'unknown':
      return { cls: 'maybe', label: '❓ Disco, series unknown' };
    default: // not a Discovery
      if (searchKind !== 'disco') return { cls: 'maybe', label: '❓ check' };
      // RRC is the best D1 mechanical donor — keep it in view
      if (/\brange rover\b/.test(t) && (/\b(classic|county)\b/.test(t) || (d.year && d.year <= 1995)))
        return { cls: 'maybe', label: '❓ Range Rover Classic — D1 donor?' };
      if (/\b(land ?rover|rover)\b/.test(t) && !LR_MODELS.test(t))
        return { cls: 'maybe', label: '❓ Land Rover, model not in title' };
      return { cls: 'other', label: '🚫 not a Discovery' };
  }
}

function isNew(firstSeen) {
  return firstSeen && Date.now() - new Date(firstSeen).getTime() < 24 * 3600 * 1000;
}

// Age in days: posting/set-in-yard date when the source gives one, else when
// this tool first saw the listing (accurate from the day you start using it).
function ageDays(r) {
  const d = r.date || (r.firstSeen || '').slice(0, 10);
  if (!d) return null;
  const t = new Date(d).getTime();
  return isNaN(t) ? null : Math.max(0, Math.floor((Date.now() - t) / 86400000));
}

function fmtMiles(m) {
  if (m == null || isNaN(m)) return null;
  return m >= 1000 ? Math.round(m / 1000) + 'k mi' : m + ' mi';
}

function fmtDate(d) {
  if (!d) return null;
  const p = d.split('-');
  return p.length === 3 ? `${+p[1]}/${+p[2]}` : d;
}

// ---------- rendering ----------
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function card(r) {
  const { cls, label } = classify(r);
  const div = document.createElement('div');
  div.className = 'card' + (r.starred ? ' starred' : '') + (r.hidden ? ' hidden-card' : '');
  div.dataset.cls = cls;

  const img = r.image
    ? `<img src="${escapeHtml(r.image)}" alt="" loading="lazy" onerror="this.outerHTML='<div class=noimg>🚙</div>'">`
    : `<div class="noimg">🚙</div>`;

  const miles = fmtMiles(r.miles);
  const date = fmtDate(r.date);
  const dist = r.distanceMi != null ? `${r.distanceMi} mi away` : null;
  const age = ageDays(r);
  const ageStr = age == null ? null : age === 0 ? 'today' : `${age}d ago`;
  const staleYard = r.category === 'in yard now' && age != null && age > 60;
  div.innerHTML = `
    ${img}
    <div class="card-body">
      <div class="badges">
        <span class="badge ${cls}">${label}</span>
        ${isNew(r.firstSeen) ? '<span class="badge new">NEW</span>' : ''}
        ${staleYard ? `<span class="badge stale">⏳ in yard ${age}d — crush risk</span>` : ''}
        <span class="badge src">${escapeHtml(r.sourceLabel || r.source)}</span>
      </div>
      <a class="card-title" href="${escapeHtml(r.url)}" target="_blank" rel="noopener">${escapeHtml(r.title)}</a>
      <div class="card-meta">
        ${r.price ? `<span class="price">${escapeHtml(r.price)}</span>` : ''}
        ${r.location ? `<span>📍 ${escapeHtml(r.location)}</span>` : ''}
        ${dist ? `<span>📏 ${escapeHtml(dist)}</span>` : ''}
        ${date ? `<span>🗓 ${escapeHtml(date)}${ageStr ? ' · ' + escapeHtml(ageStr) : ''}</span>` : ageStr ? `<span>🗓 seen ${escapeHtml(ageStr)}</span>` : ''}
        ${miles ? `<span>🛞 ${escapeHtml(miles)}</span>` : ''}
      </div>
      <div class="card-actions">
        <button class="star">${r.starred ? '★ starred' : '☆ star'}</button>
        <button class="hide">${r.hidden ? 'unhide' : 'hide'}</button>
      </div>
    </div>`;

  div.querySelector('.star').onclick = () => toggle(r, r.starred ? 'unstar' : 'star');
  div.querySelector('.hide').onclick = () => toggle(r, r.hidden ? 'unhide' : 'hide');
  return div;
}

async function toggle(r, action) {
  await fetch('/api/state', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url: r.url, action }),
  });
  if (action === 'star') r.starred = true;
  if (action === 'unstar') r.starred = false;
  if (action === 'hide') r.hidden = true;
  if (action === 'unhide') r.hidden = false;
  render();
}

function activeFilters() {
  return {
    s1: $('fS1').checked,
    s2: $('fS2').checked,
    maybe: $('fMaybe').checked,
    other: $('fOther').checked,
    hidden: $('fHidden').checked,
  };
}

function render() {
  const f = activeFilters();
  const container = $('results');
  container.innerHTML = '';
  const order = { s1: 0, s2: 1, maybe: 2, other: 3 };
  const mode = $('sortBy').value;
  // within a class: in-yard-now inventory first, then local over far, then newest
  const rank = (r) =>
    (r.category === 'in yard now' ? 0 : 2) + (r.nearby === false ? 0 : 1);
  const byDate = (a, b) =>
    (b.date || b.firstSeen || '').localeCompare(a.date || a.firstSeen || '');
  const sorted = [...lastResults].sort((a, b) => {
    if (mode === 'distance') {
      const da = a.distanceMi ?? 99999, db = b.distanceMi ?? 99999;
      if (da !== db) return da - db;
    }
    if (mode === 'date') {
      const d = byDate(a, b);
      if (d !== 0) return d;
    }
    const ca = classify(a).cls, cb = classify(b).cls;
    if (order[ca] !== order[cb]) return order[ca] - order[cb];
    if (mode === 'best' && rank(a) !== rank(b)) return rank(a) - rank(b);
    return byDate(a, b);
  });
  const maxAge = $('fAge').value;
  let shown = 0;
  for (const r of sorted) {
    const { cls } = classify(r);
    if (!f[cls]) continue;
    if (r.hidden && !f.hidden) continue;
    if (maxAge !== 'any') {
      const age = ageDays(r);
      if (age == null || age > +maxAge) continue;
    }
    container.appendChild(card(r));
    shown++;
  }
  $('resultCount').textContent = `— ${shown} shown / ${lastResults.length} found`;
  if (!shown) container.innerHTML = '<p class="hint">No results match the current filters.</p>';
}

function renderLinks(links) {
  const el = $('links');
  el.innerHTML = '';
  // bucket by group so multi-link groups (Car-Part's 8 part searches, PYP
  // yards, FB presets) can offer an open-all button — the browser side of the
  // bot-wall fallback: your browser passes challenges the server can't
  const groups = [];
  const byGroup = new Map();
  for (const l of links) {
    if (!byGroup.has(l.group)) { byGroup.set(l.group, []); groups.push(l.group); }
    byGroup.get(l.group).push(l);
  }
  for (const gname of groups) {
    const items = byGroup.get(gname);
    const g = document.createElement('div');
    g.className = 'linkgroup';
    g.textContent = gname;
    if (items.length > 1) {
      const b = document.createElement('button');
      b.className = 'mini';
      b.textContent = 'open all';
      b.title = 'Open every link in this group in its own tab';
      b.onclick = () => {
        let blocked = 0;
        for (const l of items) {
          const w = window.open(l.url, '_blank');
          if (w) w.opener = null; else blocked++;
        }
        if (blocked) alert(
          blocked + ' of ' + items.length + ' tabs were blocked — browsers allow ONE new tab per click.\n' +
          'To open the whole group at once, allow popups for this page once:\n' +
          'click the icon at the LEFT end of the address bar → Site settings → ' +
          'Pop-ups and redirects → Allow, then press "open all" again.'
        );
      };
      g.appendChild(b);
    }
    el.appendChild(g);
    for (const l of items) {
      const a = document.createElement('a');
      a.href = l.url;
      a.target = '_blank';
      a.rel = 'noopener';
      a.textContent = l.label;
      el.appendChild(a);
    }
  }
}

function renderYards(yards) {
  const el = $('yards');
  el.innerHTML = '';
  $('yardsHint').hidden = !yards.length;
  if (!yards.length) {
    el.innerHTML = '<p class="hint">No yard list for this area yet. Use the map link above, or add a pack in the regions folder (see README).</p>';
    return;
  }
  for (const y of yards) {
    const div = document.createElement('div');
    div.className = 'card';
    div.innerHTML = `
      <div class="card-body">
        <div class="yard-name">${escapeHtml(y.name)}</div>
        <div class="yard-type">${escapeHtml(y.type)}</div>
        <div class="yard-detail">📍 ${escapeHtml(y.city)}${y.distanceMi != null ? ' (~' + y.distanceMi + ' mi)' : ''}${y.address ? ' — ' + escapeHtml(y.address) : ''}</div>
        ${y.phone ? `<div class="yard-detail">📞 <a href="tel:${y.phone.replace(/\D/g, '')}">${escapeHtml(y.phone)}</a></div>` : ''}
        ${y.notes ? `<div class="yard-detail">${escapeHtml(y.notes)}</div>` : ''}
        <div class="yard-links">
          ${(y.links || []).map((l) => `<a href="${escapeHtml(l.url)}" target="_blank" rel="noopener">${escapeHtml(l.label)}</a>`).join('')}
        </div>
      </div>`;
    el.appendChild(div);
  }
}

// ---------- FB Marketplace importer ----------
// Accepts either (a) the bookmarklet's JSON (aria-labels of listing tiles) or
// (b) raw copied page text (Ctrl+A/Ctrl+C line grammar).
const BOOKMARKLET =
  `javascript:(()=>{const r=[...document.querySelectorAll("a[href*='/marketplace/item/']")]` +
  `.map(a=>({label:a.getAttribute("aria-label"),href:a.href.split("?")[0]})).filter(x=>x.label);` +
  `navigator.clipboard.writeText(JSON.stringify(r)).then(()=>alert("Copied "+r.length+` +
  `" listings \\u2014 paste into PartsCarFinder"));})();`;

// PYP inventory pages render one .pypvi_resultRow per vehicle (Cloudflare only
// lets real browsers in, so the grab has to happen in the user's tab).
const PYP_BOOKMARKLET =
  `javascript:(()=>{const r=[...document.querySelectorAll(".pypvi_resultRow")]` +
  `.map(d=>({text:d.innerText,href:(d.querySelector("a")||{}).href||null,` +
  `img:(d.querySelector("img")||{}).src||null}));` +
  `navigator.clipboard.writeText(JSON.stringify({kind:"pyp",rows:r}))` +
  `.then(()=>alert("Copied "+r.length+" PYP vehicles \\u2014 paste into PartsCarFinder"));})();`;

// Car-Part.com results are a legacy table: one <tr> per part with 8 cells —
// year/part/model, description (+ a CO2e blurb in a <div>), miles, grade,
// stock#, price, seller (name, USA-TX(city), phones), distance. Same
// Cloudflare story as PYP, so the grab happens in the user's tab.
const CARPART_BOOKMARKLET =
  `javascript:(()=>{const r=[...document.querySelectorAll("tr")]` +
  `.filter(t=>t.cells.length>=8&&/^\\d{4}\\s/.test(t.cells[0].innerText.trim()))` +
  `.map(t=>({cells:[...t.cells].map((c,i)=>i==1?[...c.childNodes].filter(n=>n.nodeName!="DIV")` +
  `.map(n=>n.textContent).join(" "):c.innerText),` +
  `href:(t.cells[t.cells.length-2].querySelector("a")||{}).href||null,` +
  `img:(t.querySelector("img[src*=wsimg]")||{}).src||null}));` +
  `navigator.clipboard.writeText(JSON.stringify({kind:"carpart",page:location.href,rows:r}))` +
  `.then(()=>alert("Copied "+r.length+" Car-Part rows \\u2014 paste into PartsCarFinder"));})();`;

function parseCarpartRows(rows, page) {
  const out = [];
  for (const row of rows || []) {
    const c = (row.cells || []).map((s) => String(s || '').trim());
    if (c.length < 8) continue;
    const [year, part = '', model = ''] = c[0].split(/\s*\n\s*/);
    const desc = c[1].replace(/\s+/g, ' ').trim();
    const seller = c[c.length - 2];
    const dist = parseInt(c[c.length - 1], 10);
    const name = seller.split(/\n/)[0].trim() || 'unknown yard';
    const [, state, city] = seller.match(/USA-([A-Z]{2})\(([^)]+)\)/) || [];
    const phone = (seller.match(/(?:1-)?\d{3}-\d{3}-\d{4}/) || [])[0];
    const miles = c[2].replace(/,/g, '');
    let location = (city ? `${city}, ${state} · ` : '') + name;
    if (phone) location += ` · ${phone}`;
    out.push({
      source: 'carpart',
      sourceLabel: 'Car-Part.com (pasted)',
      title: `${year} ${model} ${part}`.replace(/\s+/g, ' ').trim() + (desc ? ` — ${desc}` : ''),
      price: c[5] === '$Call' ? '$ Call' : c[5] || null,
      location,
      distanceMi: isNaN(dist) ? null : dist,
      miles: /^\d+$/.test(miles) ? +miles : null,
      category: 'yard stock',
      date: null,
      url: row.href || page || 'https://www.car-part.com/',
      image: row.img || null,
    });
  }
  return out;
}

function parsePypRows(rows) {
  const out = [];
  for (const row of rows || []) {
    const text = row.text || '';
    const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    const title = lines.find((l) => /^(19|20)\d{2}\s+\S/.test(l)) || lines[0];
    if (!title) continue;
    const vinM = text.match(/\b([A-HJ-NPR-Z0-9]{17})\b/);
    const series = vinM && /^SALJ/i.test(vinM[1]) ? ' — Series I'
      : vinM && /^SALT/i.test(vinM[1]) ? ' — Series II' : '';
    const rowM = text.match(/row\s*:?\s*(\w+)/i);
    const secM = text.match(/section\s*:?\s*([\w -]+?)(?:\n|row|$)/i);
    const dateM = text.match(/(\d{1,2}\/\d{1,2}\/\d{4})/);
    let loc = 'LKQ Pick Your Part';
    if (secM) loc += ' · ' + secM[1].trim();
    if (rowM) loc += ' · Row ' + rowM[1];
    out.push({
      source: 'pyp',
      sourceLabel: 'LKQ PYP (pasted)',
      title: title + series,
      price: null,
      location: loc,
      date: dateM ? dateM[1] : null,
      url: row.href || 'https://www.pyp.com/inventory/',
      image: row.img || null,
    });
  }
  return out;
}

function parseAriaJson(arr) {
  const out = [];
  for (const item of arr) {
    if (!item || typeof item.label !== 'string') continue;
    let s = item.label;
    // grammar: "TITLE, $PRICE, CITY, ST, listing {id}" — parse from the end,
    // titles may contain commas.
    let id = null;
    const idM = s.match(/,\s*listing\s+(\d+)\s*$/i);
    if (idM) { id = idM[1]; s = s.slice(0, idM.index); }
    let location = null;
    const locM = s.match(/,\s*([^,]+,\s*[A-Z]{2})\s*$/);
    if (locM) { location = locM[1]; s = s.slice(0, locM.index); }
    let price = null;
    const priceM = s.match(/,\s*(\$[\d,]+(?:\.\d\d)?|Free)\s*$/i);
    if (priceM) { price = priceM[1]; s = s.slice(0, priceM.index); }
    const title = s.trim();
    if (!title) continue;
    out.push({
      source: 'facebook',
      sourceLabel: 'FB Marketplace',
      title, price, location,
      url: item.href || (id ? `https://www.facebook.com/marketplace/item/${id}/` : '#'),
      image: null,
    });
  }
  return out;
}

function parseMarketplaceText(text) {
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const out = [];
  const priceRe = /^(\$[\d,]+(?:\.\d\d)?|free)$/i;
  const locRe = /^[A-Za-z .'-]+,\s*[A-Z]{2}$/;
  const badgeRe = /^(just listed|partner listing|pending|sponsored)$/i;
  const milesRe = /^[\d.,]+\s*k?\s*miles$/i;
  for (let i = 0; i < lines.length; i++) {
    if (!priceRe.test(lines[i])) continue;
    let j = i + 1;
    if (j < lines.length && priceRe.test(lines[j])) j++; // struck original price
    const title = lines[j];
    if (!title || priceRe.test(title) || locRe.test(title) || badgeRe.test(title)) continue;
    let location = null;
    let k = j + 1;
    if (lines[k] && (locRe.test(lines[k]) || /^ships to you$/i.test(lines[k]))) {
      location = lines[k];
      k++;
    }
    if (lines[k] && milesRe.test(lines[k])) k++; // vehicle mileage line
    out.push({
      source: 'facebook',
      sourceLabel: 'FB Marketplace (pasted)',
      title,
      price: lines[i].replace(/^free$/i, 'Free'),
      location,
      url: 'https://www.facebook.com/marketplace/category/search?query=' + encodeURIComponent(title),
      image: null,
    });
    i = k - 1;
  }
  return out;
}

function parseMarketplacePaste(text) {
  const trimmed = text.trim();
  if (trimmed.startsWith('{')) {
    try {
      const obj = JSON.parse(trimmed);
      if (obj.kind === 'pyp') return parsePypRows(obj.rows);
      if (obj.kind === 'carpart') return parseCarpartRows(obj.rows, obj.page);
    } catch { /* fall through */ }
  }
  if (trimmed.startsWith('[')) {
    try { return parseAriaJson(JSON.parse(trimmed)); } catch { /* fall through to text */ }
  }
  const parsed = parseMarketplaceText(trimmed);
  const seen = new Set();
  return parsed.filter((r) => {
    const k = r.title + '|' + r.price;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}

// pasted listings are matched by the same server code as live ones
async function labelPasted(list) {
  if (searchKind !== 'any' || !list.length) return;
  const res = await fetch('/api/classify', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      query: $('query').value.trim(),
      year_min: yearOf('yearMin'), year_max: yearOf('yearMax'),
      titles: list.map((r) => r.title),
    }),
  });
  if (res.ok) (await res.json()).forEach((m, i) => Object.assign(list[i], m));
}

$('parseBtn').onclick = async () => {
  const parsed = parseMarketplacePaste($('pasteBox').value);
  const el = $('pasteResults');
  el.innerHTML = '';
  if (!parsed.length) {
    el.innerHTML = '<p class="hint">No listings recognized. Use the bookmarklet, or copy the whole results page (Ctrl+A, Ctrl+C).</p>';
    return;
  }
  await labelPasted(parsed);
  for (const r of parsed) el.appendChild(card(r));
};

function setupBookmarklet() {
  const wire = (aId, btnId, code) => {
    const a = $(aId);
    a.setAttribute('href', code);
    a.onclick = (e) => e.preventDefault(); // it's for dragging to the bookmarks bar
    $(btnId).onclick = () =>
      navigator.clipboard.writeText(code).then(() => {
        $(btnId).textContent = 'copied ✓';
        setTimeout(() => ($(btnId).textContent = 'copy code'), 1500);
      });
  };
  wire('bookmarklet', 'copyBookmarklet', BOOKMARKLET);
  wire('pypBookmarklet', 'copyPypBookmarklet', PYP_BOOKMARKLET);
  wire('carpartBookmarklet', 'copyCarpartBookmarklet', CARPART_BOOKMARKLET);
}

// ---------- search ----------
let currentClq = PRESETS.disco.clq;

function applyPreset(name) {
  const p = PRESETS[name];
  if (!p) return;
  $('query').value = p.q;
  currentClq = p.clq;
  $('yearMin').value = $('yearMax').value = ''; // years belong to the last car
}

function yearOf(id) {
  const v = $(id).value.trim();
  return /^\d{4}$/.test(v) ? +v : null;
}

async function doSearch() {
  const btn = $('searchBtn');
  btn.disabled = true;
  $('status').textContent = 'Searching… (craigslist + offerup + yard inventories, ~10s)';
  try {
    const q = new URLSearchParams({
      q: $('query').value.trim() || 'land rover discovery',
      clq: currentClq || $('query').value.trim(),
      zip: $('zip').value.trim() || homeZip,
      radius: $('radius').value,
    });
    if (yearOf('yearMin')) q.set('year_min', yearOf('yearMin'));
    if (yearOf('yearMax')) q.set('year_max', yearOf('yearMax'));
    const res = await fetch('/api/search?' + q);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.status);
    lastResults = (data.results || []).filter((r) => r.url && r.title);
    searchKind = kindOf((data.params || {}).query || '', (data.params || {}).vehicle);
    setChipLabels(searchKind);
    render();
    renderLinks(data.links || []);
    showHome(data.params.home.zip);
    const errEl = $('errors');
    errEl.innerHTML = (data.errors || [])
      .map((e) => `<div class="error-line">⚠ ${escapeHtml(e.source)}: ${escapeHtml(e.error)}</div>`)
      .join('');
    $('status').textContent =
      `Updated ${new Date(data.fetchedAt).toLocaleTimeString()}` + (data.cached ? ' (cached)' : '');
  } catch (err) {
    $('status').textContent = 'Search failed: ' + err.message;
  } finally {
    btn.disabled = false;
  }
}

$('searchBtn').onclick = doSearch;
$('query').addEventListener('keydown', (e) => e.key === 'Enter' && doSearch());
$('query').addEventListener('input', () => {
  $('preset').value = 'custom';
  currentClq = $('query').value.trim();
});
['yearMin', 'yearMax'].forEach((id) => $(id).addEventListener('keydown', (e) => e.key === 'Enter' && doSearch()));
['fS1', 'fS2', 'fMaybe', 'fOther', 'fHidden'].forEach((id) => ($(id).onchange = render));
$('sortBy').onchange = render;
$('fAge').onchange = render;
$('preset').onchange = () => {
  applyPreset($('preset').value);
  if (PRESETS[$('preset').value]) doSearch();
  else render();
};

// a reload can restore the form's old preset/query — sync the CL query to it
if (PRESETS[$('preset').value]) applyPreset($('preset').value);
else currentClq = $('query').value.trim();

// ---------- where you are ----------
let homeZip = '';
let shownZip = null;

// title, yard list and the "make this my ZIP" button for a ZIP
async function showHome(zip) {
  $('saveZip').hidden = zip === homeZip;
  if (zip === shownZip) return;
  const h = await (await fetch('/api/home?zip=' + encodeURIComponent(zip))).json();
  if (!h.zip) return;
  shownZip = zip;
  $('place').textContent = ' — ' + h.label;
  renderYards(h.yards);
}

async function saveHome(zip) {
  const res = await fetch('/api/home', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ zip }),
  });
  const h = await res.json();
  if (!res.ok) throw new Error(h.error);
  homeZip = h.zip;
  $('saveZip').hidden = true;
}

$('saveZip').onclick = () => saveHome($('zip').value.trim()).catch((e) => ($('status').textContent = e.message));
$('zip').addEventListener('keydown', (e) => e.key === 'Enter' && doSearch());
$('setup').addEventListener('cancel', (e) => e.preventDefault()); // nothing works without a ZIP
$('setupForm').onsubmit = async (e) => {
  e.preventDefault();
  try {
    await saveHome($('setupZip').value.trim());
    $('zip').value = homeZip;
    $('setup').close();
    doSearch();
  } catch (err) {
    $('setupError').textContent = err.message;
  }
};

async function start() {
  setupBookmarklet();
  homeZip = (await (await fetch('/api/home')).json()).savedZip;
  if (!homeZip) return $('setup').showModal();
  $('zip').value = homeZip;
  doSearch();
}
start();
