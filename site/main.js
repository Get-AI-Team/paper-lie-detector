{
  const $ = (s, r = document) => r.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
  const T = JSON.parse($('#text').textContent);
  const NS = 'http://www.w3.org/2000/svg';
  const add = (p, tag, attr = {}, text) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attr) e.setAttribute(k, attr[k]);
    if (text != null) e.textContent = text;
    return p.appendChild(e);
  };

  // 复制安装 prompt
  const prompt = $('#prompt').textContent.trim().replace(/\s*\n\s*/g, '\n');
  const write = async s => {
    try { await navigator.clipboard.writeText(s); return true; } catch {
      const t = document.createElement('textarea');
      t.value = s; t.style.cssText = 'position:fixed;opacity:0';
      document.body.append(t); t.select();
      const ok = document.execCommand('copy');
      t.remove();
      return ok;
    }
  };
  for (const b of $$('.copy')) {
    const label = b.textContent;
    b.onclick = async () => {
      const ok = await write(prompt);
      b.textContent = ok ? T.copied : T.failed;
      $('#live').textContent = b.textContent;
      if (!ok) $('#install').scrollIntoView();
      setTimeout(() => { b.textContent = label; }, 2400);
    };
  }

  // 翻转图 D
  const d = $('#d'), fb = $('#flip');
  fb.onclick = () => {
    const on = d.classList.toggle('on');
    fb.textContent = on ? T.unflip : T.flip;
    $('#flipnote').textContent = on ? T.flipped : T.unflipped;
  };

  // 首屏：一排论文，扫描线经过时，指针在有问题的地方跳动
  const drawn = new WeakSet();
  function scan(svg, W, H, c) {
    const small = W < 640, n = small ? 22 : W < 1100 ? 40 : 60, pitch = W / n, h = small ? 22 : 30, top = small ? 40 : 46, base = H * (small ? .68 : .7), k = H / 300;
    const at = small ? { 4: 'err', 8: 'fab', 13: 'unc', 17: 'fal' } : { .09: 'err', .24: 'fal', .37: 'unc', .58: 'fab', .7: 'err', .84: 'fal' };
    const flag = small ? at : Object.fromEntries(Object.entries(at).map(([x, g]) => [Math.round(x * n), g]));
    const power = { fab: 78, fal: 50, unc: 24, err: 12 }, wide = { fab: 62, fal: 34, unc: 18, err: 12 };
    const color = g => `var(--${g})`;
    const f = x => {
      let y = 1.9 * Math.sin(x / 10) + 1.2 * Math.sin(x / 4.1);
      for (const i in flag) {
        const g = flag[i], u = (x - (+i + .5) * pitch) / (wide[g] * (small ? .6 : 1));
        if (Math.abs(u) < 3) y += power[g] * k * Math.exp(-u * u) * (g === 'fab' ? Math.sin(x / 4.6) * (.75 + .25 * Math.sin(x / 13)) : Math.cos((x - (+i + .5) * pitch) / 5.2));
      }
      return y;
    };
    const seg = (x0, x1, col) => {
      let s = '';
      for (let x = x0; x <= x1 + 1; x += 1.2) s += `${s ? 'L' : 'M'}${x.toFixed(1)} ${(base - f(x)).toFixed(1)}`;
      return add(svg, 'path', { d: s, fill: 'none', stroke: col, 'stroke-width': 1.8, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' });
    };
    const still = drawn.has(svg) || matchMedia('(prefers-reduced-motion:reduce)').matches, ms = 3600;
    const show = (e, x, from) => still || e.animate([from, {}], { duration: 260, delay: ms * x / W, fill: 'backwards' });
    for (let i = 0; i < n; i++) {
      const x = i * pitch + 2, g = flag[i];
      add(svg, 'rect', { x, y: top, width: pitch - 4, height: h, rx: 3, fill: '#e4e9ea' });
      if (!g) continue;
      const r = add(svg, 'rect', { x, y: top, width: pitch - 4, height: h, rx: 3, fill: color(g) });
      show(r, x, { opacity: 0 });
      if (c[g] && !(small && g === 'unc')) show(add(svg, 'text', { x: x + pitch / 2 - 2, y: top - 14, 'text-anchor': 'middle', style: `fill:${color(g)};font-weight:600;font-size:${small ? 13 : 15}px` }, c[g]), x, { opacity: 0 });
      show(add(svg, 'path', { d: `M${x + pitch / 2 - 2} ${top + h + 8}V${base - power[g] * k - 10}`, stroke: color(g), 'stroke-width': 1, 'stroke-dasharray': '2 4', opacity: .55 }), x, { opacity: 0 });
    }
    const parts = [];
    let x = 0;
    for (const i of Object.keys(flag).map(Number).sort((p, q) => p - q)) {
      const g = flag[i], m = (i + .5) * pitch, w = wide[g] * (small ? .6 : 1) * 1.7;
      const from = Math.max(x, m - w);  // 小屏上两处波动可能挨着
      parts.push([x, from, 'var(--trace)'], [from, m + w, color(g)]);
      x = m + w;
    }
    parts.push([x, W, 'var(--trace)']);
    const lines = parts.filter(([p, q]) => q > p).map(p => [p, seg(...p)]);
    if (still) return;
    drawn.add(svg);
    for (const [[a, b], p] of lines) {
      const len = p.getTotalLength();
      p.style.strokeDasharray = len;
      p.animate([{ strokeDashoffset: len }, { strokeDashoffset: 0 }], { duration: ms * (b - a) / W, delay: ms * a / W, fill: 'backwards', easing: 'linear' }).onfinish = () => { p.style.strokeDasharray = ''; };
    }
    const bar = add(svg, 'path', { d: `M0 ${top - 6}V${H}`, stroke: 'var(--ink)', 'stroke-width': 1, opacity: 0 });
    bar.animate([{ transform: 'translateX(0)', opacity: .35 }, { transform: `translateX(${W}px)`, opacity: .35 }], { duration: ms, easing: 'linear' });
  }

  // 两组数处处差同一个常数
  function parallel(svg, W, H, c) {
    const n = c.a.length, L = 30, x = i => L + 8 + i * (W - L - 16) / (n - 1), y = v => H - 26 - v * (H - 50) / 50;
    for (const v of [0, 10, 20, 30, 40, 50]) {
      add(svg, 'path', { d: `M${L} ${y(v)}H${W}`, stroke: 'var(--line)' });
      add(svg, 'text', { x: L - 8, y: y(v) + 4, 'text-anchor': 'end' }, v);
    }
    c.a.forEach((v, i) => add(svg, 'path', { d: `M${x(i)} ${y(v) - 4}V${y(c.b[i]) + 4}`, stroke: 'var(--red)', 'stroke-width': 1.5 }));
    const line = v => 'M' + v.map((q, i) => `${x(i).toFixed(1)} ${y(q).toFixed(1)}`).join('L');
    for (const [v, col] of [[c.a, 'var(--trace)'], [c.b, 'var(--ink)']]) {
      add(svg, 'path', { d: line(v), fill: 'none', stroke: col, 'stroke-width': 1.2, opacity: .45 });
      v.forEach((q, i) => add(svg, 'circle', { cx: x(i), cy: y(q), r: W < 500 ? 2.4 : 3.4, fill: col }));
    }
    add(svg, 'text', { x: x(1) + 12, y: (y(c.a[1]) + y(c.b[1])) / 2 + 4, class: 'r', style: 'font-weight:600;font-size:14px' }, c.note);
    add(svg, 'text', { x: W, y: H - 4, 'text-anchor': 'end' }, c.x);
  }

  // 里程分布：平得像随机数，到 5 万戛然而止
  function flat(svg, W, H, c) {
    const n = c.bins.length + 2, w = W / n, top = 1700, base = H - 28, y = v => base - v * (base - 26) / top;
    c.bins.forEach((v, i) => {
      add(svg, 'rect', { x: i * w + 1.5, y: y(v), width: w - 3, height: base - y(v), fill: 'var(--trace)', opacity: .55 });
      if (W > 520) add(svg, 'text', { x: (i + .5) * w, y: y(v) - 8, 'text-anchor': 'middle', style: 'font-size:12px' }, v.toLocaleString('en'));
    });
    add(svg, 'path', { d: `M0 ${base}H${W}`, stroke: 'var(--trace)' });
    add(svg, 'path', { d: `M${10 * w} ${y(1620)}V${base}`, stroke: 'var(--red)', 'stroke-width': 1.5 });
    add(svg, 'text', { x: 10 * w + 8, y: y(900), class: 'r', style: 'font-weight:600;font-size:14px' }, '0');
    [0, 10, 20, 30, 40, 50].forEach((k, i) => add(svg, 'text', { x: Math.max(0, 2 * i * w), y: H - 8, 'text-anchor': i ? 'middle' : 'start' }, k ? k + 'k' : '0'));
    add(svg, 'text', { x: W, y: H - 8, 'text-anchor': 'end' }, c.x);
  }

  // 排好序的表里错位的行
  function order(svg, W, H, c) {
    const n = c.v.length, L = 26, x = i => L + 8 + i * (W - L - 16) / (n - 1), y = v => H - 28 - v * (H - 56) / 15, off = new Set(c.off);
    for (const v of [0, 5, 10, 15]) {
      add(svg, 'path', { d: `M${L} ${y(v)}H${W}`, stroke: 'var(--line)' });
      add(svg, 'text', { x: L - 8, y: y(v) + 4, 'text-anchor': 'end' }, v);
    }
    const keep = c.v.map((v, i) => [i, v]).filter(([i]) => !off.has(i));
    add(svg, 'path', { d: 'M' + keep.map(([i, v]) => `${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('L'), fill: 'none', stroke: 'var(--trace)', 'stroke-width': 1.5 });
    c.v.forEach((v, i) => {
      const bad = off.has(i);
      if (bad) {
        const next = keep.find(([j]) => j > i)[1];
        add(svg, 'path', { d: `M${x(i)} ${y(next)}V${y(v)}`, stroke: 'var(--red)', 'stroke-width': 1.5, opacity: .5 });
      }
      add(svg, 'circle', { cx: x(i), cy: y(v), r: bad ? 5 : 3.2, fill: bad ? 'var(--red)' : 'var(--trace)' });
    });
    add(svg, 'text', { x: W, y: H - 6, 'text-anchor': 'end' }, c.x);
  }

  const kinds = { scan, parallel, flat, order };
  const ro = new ResizeObserver(list => {
    for (const { target: s } of list) {
      const W = s.clientWidth, H = s.clientHeight;
      if (!W || s.dataset.w === String(W)) continue;
      s.dataset.w = W;
      s.replaceChildren();
      s.setAttribute('viewBox', `0 0 ${W} ${H}`);
      kinds[s.dataset.kind](s, W, H, T[s.dataset.kind]);
    }
  });
  $$('svg[data-kind]').forEach(s => ro.observe(s));
}
