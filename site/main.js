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

  // 首屏的测谎曲线：平稳，一次抖动，一阵剧烈波动
  const drawn = new WeakSet();
  function trace(svg, W, H) {
    const y0 = H * .56, small = W < 640;
    const p1 = W * (small ? .24 : .31), a = W * (small ? .52 : .59), b = W * (small ? .97 : .9), k = H / 300;
    const calm = x => 2.1 * Math.sin(x / 10) + 1.3 * Math.sin(x / 4.1);
    const f = x => calm(x) + 50 * k * Math.exp(-(((x - p1) / 9) ** 2)) - 22 * k * Math.exp(-(((x - p1 - 21) / 9) ** 2))
      + Math.max(0, Math.min(1, (x - a) / 60, (b - x) / 60)) * k * (78 * Math.sin(x / 6.1) * Math.sin(x / 41 + .6) + 34 * Math.sin(x / 3.7 + 1.9) * Math.cos(x / 67));
    const seg = (x0, x1, color) => {
      let s = '';
      for (let x = x0; x <= x1 + 1; x += 1.5) s += `${s ? 'L' : 'M'}${x.toFixed(1)} ${(y0 - f(x)).toFixed(1)}`;
      return add(svg, 'path', { d: s, fill: 'none', stroke: color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' });
    };
    const parts = [seg(0, p1 - 24, 'var(--trace)'), seg(p1 - 24, p1 + 48, 'var(--mint)'), seg(p1 + 48, a, 'var(--trace)'), seg(a, b, 'var(--red)'), seg(b, W, 'var(--trace)')];
    add(svg, 'text', { x: p1, y: y0 - 50 * k - 20, 'text-anchor': 'middle', style: 'fill:var(--mint)' }, T.oops);
    add(svg, 'text', { x: (a + b) / 2, y: y0 - 104 * k - 16, 'text-anchor': 'middle', style: 'fill:var(--red)' }, T.fraud);
    if (drawn.has(svg) || matchMedia('(prefers-reduced-motion:reduce)').matches) return;
    drawn.add(svg);
    let at = 0;
    const len = parts.map(p => p.getTotalLength()), all = len.reduce((x, y) => x + y);
    parts.forEach((p, i) => {
      const ms = 2400 * len[i] / all;
      p.style.strokeDasharray = len[i];
      p.animate([{ strokeDashoffset: len[i] }, { strokeDashoffset: 0 }], { duration: ms, delay: at, fill: 'backwards', easing: 'linear' })
        .onfinish = () => { p.style.strokeDasharray = ''; };
      at += ms;
    });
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

  const kinds = { trace, parallel, flat, order };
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
