/* ============================================================
   app.js — XLibrary Result v2
   All UI interaction logic for the HTML report.
   No external dependencies. Requires design-system.css + components.css.
   ============================================================ */

/* ---- Theme ---- */
function toggleTheme() {
  var h = document.documentElement;
  var d = h.classList.toggle('dark');
  h.classList.toggle('light', !d);
  localStorage.setItem('theme', d ? 'dark' : 'light');
  var si = document.getElementById('sun-i');
  var mi = document.getElementById('moon-i');
  if (si) si.classList.toggle('hidden', d);
  if (mi) mi.classList.toggle('hidden', !d);
}

(function () {
  var s = localStorage.getItem('theme');
  var p = window.matchMedia('(prefers-color-scheme:dark)').matches;
  if (s === 'dark' || (!s && p)) {
    document.documentElement.classList.replace('light', 'dark');
    var si = document.getElementById('sun-i');
    var mi = document.getElementById('moon-i');
    if (si) si.classList.add('hidden');
    if (mi) mi.classList.remove('hidden');
  }
}());

/* ---- Quick Failures panel ---- */
function toggleQF() {
  var c = document.getElementById('qf-ct');
  var v = document.getElementById('qfc');
  if (c) c.classList.toggle('show');
  if (v) v.classList.toggle('open');
}

/* ---- Accordion (API Config / Test Data) ---- */
function toggleAcc(b) {
  var c = b.nextElementSibling;
  var v = b.querySelector('.acc-chev');
  if (v) v.classList.toggle('open');
  if (c.style.maxHeight) {
    c.style.maxHeight = null;
  } else {
    c.style.maxHeight = c.scrollHeight + 'px';
  }
}

/* ---- Step cards ---- */
function toggleStep(h) {
  var b = h.parentElement.querySelector('.sbody');
  var c = h.querySelector('.schev');
  if (!b) return;
  if (b.style.maxHeight) {
    b.style.maxHeight = null;
    b.classList.remove('expanded');
    if (c) c.classList.remove('open');
  } else {
    b.style.maxHeight = b.scrollHeight + 'px';
    b.classList.add('expanded');
    if (c) c.classList.add('open');
  }
}
/* Legacy alias */
var togS = toggleStep;

function expAll() {
  document.querySelectorAll('.tc-panel:not(.hidden) .sbody').forEach(function (b) {
    b.style.maxHeight = b.scrollHeight + 'px';
    b.classList.add('expanded');
    var c = b.parentElement.querySelector('.sh .schev');
    if (c) c.classList.add('open');
  });
}

function colAll() {
  document.querySelectorAll('.tc-panel:not(.hidden) .sbody').forEach(function (b) {
    b.style.maxHeight = null;
    b.classList.remove('expanded');
    var c = b.parentElement.querySelector('.sh .schev');
    if (c) c.classList.remove('open');
  });
}

/* ---- Sidebar / Test Case switching ---- */
function showTestCaseTab(id, el) {
  document.querySelectorAll('.sidebar-item').forEach(function (i) { i.classList.remove('active'); });
  if (el) el.classList.add('active');
  document.querySelectorAll('.tc-panel').forEach(function (p) { p.classList.add('hidden'); });
  var p = document.getElementById('tab-' + id);
  if (p) p.classList.remove('hidden');
}
/* Legacy alias */
var showTC = showTestCaseTab;

function goTC(id) {
  var si = document.getElementById('btn-tab-' + id);
  showTestCaseTab(id, si);
  var p = document.getElementById('tab-' + id);
  if (p) p.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function goStep(tc, sn) {
  goTC(tc);
  setTimeout(function () {
    var s = document.getElementById(tc + '-s' + sn);
    if (s) {
      s.scrollIntoView({ behavior: 'smooth', block: 'center' });
      var b = s.querySelector('.sbody');
      var c = s.querySelector('.schev');
      if (b && !b.style.maxHeight) {
        b.style.maxHeight = b.scrollHeight + 'px';
        if (c) c.classList.add('open');
      }
    }
  }, 150);
}

function goStepById(tc, stepId) {
  goTC(tc);
  setTimeout(function () {
    var s = document.getElementById(stepId);
    if (s) {
      s.scrollIntoView({ behavior: 'smooth', block: 'center' });
      var b = s.querySelector('.sbody');
      var c = s.querySelector('.schev');
      if (b && !b.style.maxHeight) {
        b.style.maxHeight = b.scrollHeight + 'px';
        b.classList.add('expanded');
        if (c) c.classList.add('open');
      }
    }
  }, 150);
}

/* ---- API Tabs ---- */
function swTab(b, id) {
  var tg = b.parentElement;
  tg.querySelectorAll('.atab').forEach(function (t) { t.classList.remove('active'); });
  b.classList.add('active');
  var pr = tg.parentElement;
  pr.querySelectorAll('.atab-c').forEach(function (c) { c.classList.remove('active'); });
  var t = document.getElementById(id);
  if (t) t.classList.add('active');
}

/* ---- Results table filter & search ---- */
function filterSt(s, b) {
  document.querySelectorAll('.filter-btn').forEach(function (x) { x.classList.remove('active'); });
  b.classList.add('active');
  document.querySelectorAll('#rtb tr').forEach(function (r) {
    r.style.display = (s === 'all' || r.dataset.status === s) ? '' : 'none';
  });
}

function filterTbl(q) {
  var l = q.toLowerCase();
  document.querySelectorAll('#rtb tr').forEach(function (r) {
    r.style.display = r.textContent.toLowerCase().includes(l) ? '' : 'none';
  });
}

/* ---- Detail rows (expandable failure info in table) ---- */
function togDetail(tr) {
  var dr = tr.nextElementSibling;
  if (!dr || !dr.classList.contains('detail-row')) return;
  dr.classList.toggle('collapsed');
  var chev = tr.querySelector('.detail-chev');
  if (chev) chev.classList.toggle('rotated');
}

/* ---- List comparison card toggle ---- */
function togListCard(hdr) {
  var card = hdr.parentElement;
  var body = card.querySelector('.li-body');
  var chev = hdr.querySelector('.li-chev');
  if (!body) return;
  var isOpen = card.classList.toggle('open');
  if (chev) chev.classList.toggle('open', isOpen);
}

/* ---- Diff view toggle (3-mode: Table / JSON / Inline) ---- */
function togDiffView(btn, id, mode) {
  var w = document.getElementById(id);
  if (!w) return;
  btn.closest('.diff-mode').querySelectorAll('button').forEach(function (b) { b.classList.remove('active'); });
  btn.classList.add('active');
  var tbl = w.querySelector('.diff-grid');
  var jvg = w.querySelector('.diff-jv-grid');
  var il  = w.querySelector('.diff-inline');
  if (tbl) tbl.style.display = mode === 'table' ? '' : 'none';
  if (jvg) jvg.style.display = mode === 'json' ? 'grid' : 'none';
  if (il) {
    il.style.display = mode === 'inline' ? 'block' : 'none';
    if (mode === 'inline') {
      var m = il.querySelector('.dr.mis');
      if (m) setTimeout(function () { m.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, 80);
    }
  }
  /* Re-fit sbody height after content swap */
  var sb = w.closest('.sbody');
  if (sb && sb.classList.contains('expanded')) {
    sb.style.maxHeight = sb.scrollHeight + 'px';
  }
}

/* ---- List diff viewer toggle (Cards / JSON / Inline) ---- */
function togListDiffView(btn, id, mode) {
  var w = document.getElementById(id);
  if (!w) return;
  btn.closest('.diff-mode').querySelectorAll('button').forEach(function (b) { b.classList.remove('active'); });
  btn.classList.add('active');
  var cards = w.querySelector('.li-cards');
  var jvg   = w.querySelector('.diff-jv-grid');
  var il    = w.querySelector('.diff-inline');
  if (cards) cards.style.display = mode === 'cards' ? '' : 'none';
  if (jvg) jvg.style.display = mode === 'json' ? 'grid' : 'none';
  if (il) {
    il.style.display = mode === 'inline' ? 'block' : 'none';
    if (mode === 'inline') {
      var m = il.querySelector('.dr.mis');
      if (m) setTimeout(function () { m.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, 80);
    }
  }
  /* Re-fit sbody height after content swap */
  var sb = w.closest('.sbody');
  if (sb && sb.classList.contains('expanded')) {
    sb.style.maxHeight = sb.scrollHeight + 'px';
  }
}

/* Legacy 2-mode diff toggle (backward compat) */
function togDiff(btn, id) {
  var w = document.getElementById(id);
  if (!w) return;
  btn.closest('.diff-mode').querySelectorAll('button').forEach(function (b) { b.classList.remove('active'); });
  btn.classList.add('active');
  var inline = btn.getAttribute('data-mode') === 'inline';
  var g  = w.querySelector('.diff-grid');
  var il = w.querySelector('.diff-inline');
  if (g) g.style.display = inline ? 'none' : '';
  if (il) {
    il.style.display = inline ? 'block' : 'none';
    if (inline) {
      var m = il.querySelector('.dr.mis');
      if (m) setTimeout(function () { m.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, 80);
    }
  }
}

/* Jump to first mismatch */
function jmpMis(id) {
  var w = document.getElementById(id);
  if (!w) return;
  var il = w.querySelector('.diff-inline');
  var g  = w.querySelector('.diff-grid');
  var active = (il && il.style.display === 'block') ? il : g;
  if (!active) return;
  var m = active.querySelector('.dr.mis');
  if (m) m.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

/* ---- Assert Coverage overlay ---- */
function togAssert(cid, fields) {
  var c = document.getElementById(cid);
  if (!c) return;
  var btn = c.querySelector('.jv-assert-btn');
  var bdg = c.querySelector('.jv-assert-bdg');
  var on = c.classList.toggle('jv-assert-on');
  if (btn) btn.textContent = on ? 'Hide Coverage' : 'Show Assert Coverage';
  if (bdg) bdg.style.display = on ? 'inline-flex' : 'none';
  var allItems = c.querySelectorAll('.jv-ch>.jv-r, .jv-ch>.jv-nd');
  allItems.forEach(function (el) {
    var k = el.querySelector('.jv-k');
    if (!k) return;
    var kn = k.textContent.replace(/"/g, '');
    el.classList.remove('jv-asserted', 'jv-unasserted');
    if (on) { el.classList.add(fields.indexOf(kn) >= 0 ? 'jv-asserted' : 'jv-unasserted'); }
  });
}

/* ---- Copy & Toast ---- */
var _toastTimer = null;

function showToast(msg) {
  var t = document.getElementById('toast');
  if (!t) return;
  t.textContent = (msg || 'Copied to clipboard') + '  ✓';
  t.classList.add('show');
  if (_toastTimer) clearTimeout(_toastTimer);
  _toastTimer = setTimeout(function () { t.classList.remove('show'); }, 2000);
}

function cpTxt(b, id) {
  var e = document.getElementById(id);
  if (e) {
    navigator.clipboard.writeText(e.textContent).then(function () { showToast('Copied to clipboard'); });
  }
}

/* ---- Run-note persistence ---- */
function saveNote(key, value) {
  try { localStorage.setItem(key, value); } catch (e) { /* storage unavailable */ }
}

function loadNote(key, textareaId) {
  try {
    var v = localStorage.getItem(key);
    var el = document.getElementById(textareaId);
    if (v && el) el.value = v;
  } catch (e) { /* storage unavailable */ }
}

/* ---- Image Lightbox ---- */
function openImageModal(src) {
  var modal = document.getElementById('image-modal');
  var img = document.getElementById('modal-img');
  if (modal && img) {
    img.src = src;
    modal.style.display = 'flex';
    document.body.style.overflow = 'hidden';
  }
}

function closeImageModal(event) {
  var modal = document.getElementById('image-modal');
  if (!modal) return;
  if (!event || event.target === modal || (event.target && event.target.closest && event.target.closest('.modal-close'))) {
    modal.style.display = 'none';
    document.body.style.overflow = '';
  }
}

document.addEventListener('keydown', function (e) {
  if (e.key === 'Escape') closeImageModal();
});

/* ---- Back to Top FAB ---- */
window.addEventListener('scroll', function () {
  var fab = document.getElementById('fab-top');
  if (fab) fab.classList.toggle('show', window.scrollY > 300);
});

/* ---- Diff Viewer tab switcher ---- */
function dvMode(btn) {
  var viewer = btn.closest('.diff-viewer');
  if (!viewer) return;
  var target = btn.dataset.target;
  viewer.querySelectorAll('.dv-tab').forEach(function (t) { t.classList.toggle('active', t === btn); });
  viewer.querySelectorAll('.dv-mode').forEach(function (p) {
    var show = p.dataset.mode === target;
    if (show) p.removeAttribute('hidden'); else p.setAttribute('hidden', '');
  });
}

/* ---- JSON Viewer auto-init ---- */
function initJV() {
  document.querySelectorAll('.jv:not([data-jv-init])').forEach(function (c) {
    c.setAttribute('data-jv-init', '1');
    var script = c.querySelector('script[type="application/json"]');
    if (!script) return;
    try {
      var data = JSON.parse(script.textContent);
      var title = c.dataset.title || '';
      var exp = c.dataset.expanded !== '0' && c.dataset.expanded !== 'false';
      if (typeof rJV === 'function') rJV(c.id, data, title, exp);
    } catch (e) { /* skip malformed JSON */ }
  });
}

/* ---- DOMContentLoaded init ---- */
document.addEventListener('DOMContentLoaded', function () {
  /* Activate first sidebar item if none active */
  var first = document.querySelector('.sidebar-item');
  if (first && !document.querySelector('.sidebar-item.active')) {
    first.click();
  }

  /* Activate first TC panel if none visible */
  var panels = document.querySelectorAll('.tc-panel');
  var hasVisible = Array.from(panels).some(function (p) { return !p.classList.contains('hidden'); });
  if (!hasVisible && panels.length > 0) {
    panels[0].classList.remove('hidden');
  }

  /* Initialize all JSON viewer containers */
  initJV();
});
