(() => {
  // ---- generic tooltip for [data-tip]
  const tip = document.getElementById('tip');
  document.addEventListener('pointermove', e => {
    const t = e.target.closest && e.target.closest('[data-tip]');
    if (!t) { tip.hidden = true; return; }
    tip.textContent = t.getAttribute('data-tip');
    tip.hidden = false;
    const x = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8);
    tip.style.left = x + 'px'; tip.style.top = (e.clientY + 16) + 'px';
  });

  // ---- ranking table: search, filter, sort
  const table = document.getElementById('rank');
  if (table) {
    const rows = [...table.tBodies[0].rows];
    const q = document.getElementById('q'), sec = document.getElementById('fsector');
    const chips = document.getElementById('fregion'), count = document.getElementById('count');
    let region = '';
    const apply = () => {
      const s = q.value.trim().toLowerCase(); let n = 0;
      rows.forEach(r => {
        const ok = (!region || r.dataset.region === region) && (!sec.value || r.dataset.sector === sec.value)
          && (!s || r.dataset.search.includes(s));
        r.hidden = !ok; if (ok) n++;
      });
      count.textContent = `Showing ${n} of ${rows.length} companies`;
    };
    q.addEventListener('input', apply); sec.addEventListener('change', apply);
    chips.addEventListener('click', e => {
      const b = e.target.closest('button'); if (!b) return;
      chips.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b));
      region = b.dataset.r; apply();
    });
    table.tHead.addEventListener('click', e => {
      const th = e.target.closest('th[data-k]'); if (!th) return;
      const k = th.dataset.k, numeric = th.dataset.t === 'n';
      let dir = th.classList.contains('desc') ? 'asc' : (th.classList.contains('asc') ? 'desc' : (numeric && k !== 'rank' ? 'desc' : 'asc'));
      table.tHead.querySelectorAll('th').forEach(x => x.classList.remove('asc', 'desc'));
      th.classList.add(dir);
      const m = dir === 'asc' ? 1 : -1;
      rows.sort((a, b) => numeric ? (parseFloat(a.dataset[k]) - parseFloat(b.dataset[k])) * m
                                  : a.dataset[k].localeCompare(b.dataset[k]) * m);
      rows.forEach(r => table.tBodies[0].appendChild(r));
    });
    apply();
  }

  // ---- price chart crosshair
  document.querySelectorAll('.linechart svg[data-series]').forEach(svg => {
    const S = JSON.parse(svg.dataset.series), fig = svg.parentNode;
    const g = svg.querySelector('.cross'), line = g.querySelector('line'), dot = g.querySelector('circle');
    const box = fig.querySelector('.ctip'), vb = svg.viewBox.baseVal;
    const fmt = v => v.toLocaleString('en-US', {maximumFractionDigits: v > 100 ? 0 : 2});
    const move = e => {
      const r = svg.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width * vb.width;
      const i = Math.max(0, Math.min(S.v.length - 1, Math.round((x - S.x0) / S.iw * (S.v.length - 1))));
      const px = S.x0 + i / (S.v.length - 1) * S.iw;
      const py = S.pt + (1 - (S.v[i] - S.lo) / (S.hi - S.lo)) * S.ih;
      line.setAttribute('x1', px); line.setAttribute('x2', px);
      dot.setAttribute('cx', px); dot.setAttribute('cy', py);
      g.setAttribute('visibility', 'visible');
      const d = new Date(S.d[i] + 'T00:00:00Z').toLocaleDateString('en-GB', {day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC'});
      box.textContent = `${d} · ${fmt(S.v[i])} ${S.cur}`; box.hidden = false;
      box.style.left = (px / vb.width * r.width) + 'px';
    };
    svg.addEventListener('pointermove', move);
    svg.addEventListener('pointerleave', () => { g.setAttribute('visibility', 'hidden'); box.hidden = true; });
  });
})();
