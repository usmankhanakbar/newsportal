/* NewsHub assistant. Opens from the launcher, asks /api/assistant/, and shows the stories or deals it finds in the
   main panel (with a button back to the page). Everything shown is built with textContent, never innerHTML. */
(function () {
  const $ = (id) => document.getElementById(id);
  const panel = $('assist'), log = $('assist-log'), form = $('assist-form'), input = $('assist-input');
  const launcher = $('assist-launcher'), bubble = $('assist-bubble'), results = $('assist-results');
  if (!panel || !form) return;
  const main = document.getElementById('main');
  const history = [];
  let last = null, busy = false;

  function el(tag, props, kids) {
    const n = Object.assign(document.createElement(tag), props || {});
    (kids || []).forEach((k) => k && n.append(k));
    return n;
  }
  function say(text, who, extra) {
    const m = el('div', { className: 'msg ' + who, textContent: text });
    if (extra) m.append(document.createElement('br'), extra);
    log.append(m);
    log.scrollTop = log.scrollHeight;
    return m;
  }

  function open() {
    document.body.classList.add('assist-open');
    try { localStorage.setItem('newshub-assist-seen', '1'); } catch (e) {}
    if (!log.children.length) {
      say('May I help you? Ask me about today’s news, any day in the past year, or what’s on sale.', 'bot');
    }
    setTimeout(() => input.focus(), 50);
  }
  function close() {
    document.body.classList.remove('assist-open');
    launcher.querySelector('button').focus();
  }
  launcher.addEventListener('click', open);
  $('assist-close').addEventListener('click', close);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && document.body.classList.contains('assist-open')) close();
  });
  try { if (localStorage.getItem('newshub-assist-seen')) bubble.hidden = true; } catch (e) {}

  // ---- results in the main panel ----
  const pageParts = () => [...main.children].filter((c) => c !== results);
  function showResults(data, question) {
    results.replaceChildren();
    const nS = data.stories.length, nD = data.deals.length;
    const head = el('div', { className: 'assist-results-head' }, [
      el('div', {}, [
        el('h2', { textContent: 'From the assistant' }),
        el('p', { textContent: '“' + question + '”: ' +
          [nS && nS + ' stor' + (nS === 1 ? 'y' : 'ies'), nD && nD + ' deal' + (nD === 1 ? '' : 's')].filter(Boolean).join(' and ') }),
      ]),
      el('button', { type: 'button', className: 'assist-back', textContent: 'Back to the page', onclick: hideResults }),
    ]);
    results.append(head);
    if (nS) {
      if (nD) results.append(el('h3', { className: 'group', textContent: 'News' }));
      const ul = el('ul', { className: 'story-list' });
      data.stories.forEach((s, i) => {
        const li = el('li', { className: 'story' }, [
          el('p', { className: 'a-meta' }, ['Story ' + (i + 1) + '  |  ' + s.paper + '  |  ',
                                             el('a', { href: s.archive, textContent: s.day_label })]),
          el('h3', { className: 'story-title' }, [el('a', { href: s.link, target: '_blank', rel: 'noopener', textContent: s.title })]),
          s.text ? el('p', { className: 'a-text', textContent: s.text }) : null,
        ]);
        Object.assign(li.dataset, { url: s.link, paper: s.paper, title: s.title, brief: s.text || '' });
        ul.append(li);
      });
      results.append(ul);
    }
    if (nD) {
      if (nS) results.append(el('h3', { className: 'group', textContent: 'Deals' }));
      const ul = el('ul', { className: 'a-deals' });
      data.deals.forEach((d, i) => {
        const rel = (d.sponsored ? 'sponsored ' : '') + 'noopener';
        const pic = el('a', { className: 'pic', href: d.url, target: '_blank', rel, tabIndex: -1 });
        if (d.image) pic.append(el('img', { src: d.image, alt: '', loading: 'lazy', referrerPolicy: 'no-referrer', onerror() { this.remove(); } }));
        if (d.off) pic.append(el('span', { className: 'off', textContent: '−' + d.off + '%' }));
        const price = el('p', { className: 'price', textContent: 'Rs ' + d.price });
        if (d.original_price) price.append(el('s', { textContent: 'Rs ' + d.original_price }));
        ul.append(el('li', { className: 'a-deal' }, [
          pic, el('p', { className: 'store', textContent: 'Deal ' + (i + 1) + '  |  ' + d.store }),
          el('h3', { className: 'title' }, [el('a', { href: d.url, target: '_blank', rel, textContent: d.title })]),
          price, d.ends ? el('p', { className: 'a-meta', style: 'margin-top:.3rem;color:var(--ink-soft)', textContent: 'Ends ' + d.ends }) : null,
        ]));
      });
      results.append(ul);
      if (data.deals.some((d) => d.sponsored)) {
        results.append(el('p', { className: 'disclosure', style: 'margin-top:1.2rem;font-size:.85rem;color:var(--ink-soft)',
          textContent: 'Some links are affiliate links: NewsHub may earn a commission if you buy through them.' }));
      }
    }
    if (results.hidden) {  // remember what the page itself had hidden, only when switching away from it
      pageParts().forEach((c) => { c.dataset.assistHidden = c.hidden ? 'keep' : ''; c.hidden = true; });
    }
    results.hidden = false;
    main.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
    results.querySelector('.assist-back').focus({ preventScroll: true });
  }
  function hideResults() {
    results.hidden = true;
    pageParts().forEach((c) => { if (c.dataset.assistHidden !== 'keep') c.hidden = false; delete c.dataset.assistHidden; });
  }

  // ---- asking ----
  async function ask(question) {
    if (busy || !question) return;
    busy = true;
    form.querySelector('button').disabled = true;
    say(question, 'me');
    const wait = say('Looking through the news and deals…', 'bot wait');
    try {
      const r = await fetch('/api/assistant/', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: question, history }),
      });
      const data = await r.json();
      wait.remove();
      let extra = null;
      if ((data.stories || []).length || (data.deals || []).length) {
        last = { data, question };
        extra = el('button', { type: 'button', className: 'show-results', textContent: 'Show them in the main panel',
                               onclick: () => showResults(last.data, last.question) });
        showResults(data, question);
      }
      // The model cites [S2] and [D1]; readers see "(story 2)" and "(deal 1)", matching the numbered results.
      const reply = (data.reply || 'Sorry, I couldn’t answer that.')
        .replace(/\[S(\d+)\]/g, '(story $1)').replace(/\[D(\d+)\]/g, '(deal $1)');
      say(reply, 'bot', extra);
      history.push({ role: 'user', content: question }, { role: 'assistant', content: data.reply || '' });
      history.splice(0, Math.max(0, history.length - 6));
    } catch (e) {
      wait.remove();
      say('I couldn’t reach the server. Check your connection and try again.', 'bot');
    } finally {
      busy = false;
      form.querySelector('button').disabled = false;
      input.focus();
    }
  }
  form.addEventListener('submit', (e) => { e.preventDefault(); const q = input.value.trim(); input.value = ''; ask(q); });
  document.querySelectorAll('#assist-chips button').forEach((b) => b.addEventListener('click', () => ask(b.dataset.q)));
})();
