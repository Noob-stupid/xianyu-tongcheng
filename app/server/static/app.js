/* 望都同城求助 · 前端逻辑（原生 JS，无框架） */
(function () {
  'use strict';

  var state = {
    items: [],
    total: 0,
    offset: 0,
    limit: 30,
    filters: { q: '', category: '', hours: 96, starred: false, view: 'demand', district: '' },
    cfg: null,
    stats: null,
    polling: null
  };

  var HOUR_CHIPS = [
    { v: 24, label: '24小时' },
    { v: 96, label: '3天内' },
    { v: 168, label: '7天内' },
    { v: 0, label: '全部' }
  ];

  function el(id) { return document.getElementById(id); }

  function esc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  var NATIVE = (typeof window !== 'undefined' && window.FishNative) ? window.FishNative : null;

  function parseQuery(path) {
    var qi = path.indexOf('?');
    var out = { path: qi >= 0 ? path.slice(0, qi) : path, query: {} };
    if (qi >= 0) {
      path.slice(qi + 1).split('&').forEach(function (kv) {
        if (!kv) return;
        var p = kv.split('=');
        out.query[decodeURIComponent(p[0])] = decodeURIComponent(p[1] || '');
      });
    }
    return out;
  }

  function nativeApi(path, opts) {
    var parsed = parseQuery(path);
    var method = opts.method || 'GET';
    var raw = NATIVE.call(method, parsed.path, JSON.stringify(opts.body || {}),
      JSON.stringify(parsed.query));
    var d = JSON.parse(raw);
    if (!d || d.ok === false) throw new Error((d && d.error) || '接口出错');
    return Promise.resolve(d);
  }

  function api(path, opts) {
    opts = opts || {};
    if (NATIVE) {
      try { return nativeApi(path, opts); }
      catch (e) { return Promise.reject(e); }
    }
    var init = { method: opts.method || 'GET', headers: {} };
    if (init.method === 'POST') {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body || {});
    }
    return fetch(path, init).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: '返回不是 JSON' }; });
    }).then(function (d) {
      if (!d || d.ok === false) {
        var msg = (d && d.error) || '接口出错';
        throw new Error(msg);
      }
      return d;
    });
  }

  var toastTimer = null;
  function toast(msg) {
    var t = el('toast');
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.hidden = true; }, 2600);
  }

  function timeAgo(ts) {
    if (!ts) return '';
    var now = Math.floor(Date.now() / 1000);
    var d = now - Math.floor(ts);
    if (d < 60) return '刚刚';
    if (d < 3600) return Math.floor(d / 60) + ' 分钟前';
    if (d < 86400) return Math.floor(d / 3600) + ' 小时前';
    if (d < 86400 * 7) return Math.floor(d / 86400) + ' 天前';
    var dt = new Date(ts * 1000);
    return (dt.getMonth() + 1) + '月' + dt.getDate() + '日';
  }

  function fmtPrice(p) {
    if (p === null || p === undefined || p === '' || isNaN(p)) return { text: '价格未知', cls: '' };
    var n = Number(p);
    if (!isFinite(n)) return { text: '价格未知', cls: '' };
    if (n === 0) return { text: '免费/待议', cls: ' free' };
    var s = n % 1 === 0 ? String(n) : n.toFixed(2);
    return { text: '¥' + s, cls: '' };
  }

  var KIND_LABEL = { demand: '客户求助', supply: '同行', lead: '引流', unknown: '' };

  function kindTag(kind) {
    if (!kind || kind === 'unknown') return '';
    return '<span class="tag kind-' + kind + '">' + (KIND_LABEL[kind] || kind) + '</span>';
  }

  function localLabel(level) {
    if (level === 'county') return { text: '望都', cls: ' local' };
    if (level === 'city') return { text: '保定', cls: '' };
    return null;
  }

  /* ---------- 数据加载 ---------- */
  function loadState() {
    return api('/api/state').then(function (d) {
      state.cfg = d.config;
      state.stats = d.stats;
      state.progress = d.progress;
      state.watch = d.watch;
      if (state.filters.hours === null) state.filters.hours = d.config.ui.default_hours;
      renderHeader();
      renderChips();
      renderNotice();
      if (d.progress && d.progress.running) startPoll();
      else if (d.progress) renderStrip(d.progress);
      return d;
    }).catch(function (e) { toast('加载配置失败：' + e.message); });
  }

  function loadItems(reset) {
    if (reset) { state.offset = 0; state.items = []; }
    var p = new URLSearchParams();
    p.set('limit', String(state.limit));
    p.set('offset', String(state.offset));
    if (state.filters.q) p.set('q', state.filters.q);
    if (state.filters.category) p.set('category', state.filters.category);
    if (state.filters.district) p.set('district', state.filters.district);
    if (state.filters.starred) p.set('starred', '1');
    if (state.filters.hours) p.set('hours', String(state.filters.hours));
    var view = state.filters.view;
    if (view === 'fresh') {
      p.set('sort', 'publish');
      p.set('minutes', '180');
    } else if (view === 'demand') {
      p.set('kind', 'demand');
      p.set('sort', 'publish');
    } else if (view === 'supply') {
      p.set('kind', 'supply');
      p.set('sort', 'publish');
    } else if (view === 'lead') {
      p.set('kind', 'lead');
      p.set('leads', '1');
    }
    return api('/api/items?' + p.toString()).then(function (d) {
      state.total = d.total;
      state.items = state.items.concat(d.items);
      state.offset = state.items.length;
      renderList();
    }).catch(function (e) { toast('读取列表失败：' + e.message); });
  }

  /* ---------- 渲染 ---------- */
  function renderHeader() {
    var s = state.stats || { total: 0, today: 0 };
    el('brand-sub').textContent = '闲鱼 · 今日新增 ' + s.today + ' · 共 ' + s.total + ' 条';
  }

  var VIEWS = [
    { id: 'demand', label: '客户求助' },
    { id: 'fresh', label: '最新 3 小时' },
    { id: 'supply', label: '同行接单' },
    { id: 'all', label: '全部' },
    { id: 'lead', label: '引流帖' }
  ];

  function renderViews() {
    var kinds = (state.stats && state.stats.kinds) || {};
    var counts = {
      fresh: (state.stats && state.stats.fresh) || 0,
      all: (state.stats && state.stats.total) || 0,
      demand: kinds.demand || 0,
      supply: kinds.supply || 0,
      lead: kinds.lead || 0
    };
    var html = '';
    VIEWS.forEach(function (v) {
      if (v.id === 'lead' && !counts.lead) return;
      html += '<button class="chip' + (state.filters.view === v.id ? ' on' : '') +
        '" data-view="' + v.id + '">' + v.label +
        '<span class="n">' + (counts[v.id] || 0) + '</span></button>';
    });
    el('views').innerHTML = html;
  }

  function renderDists() {
    var dists = (state.stats && state.stats.districts) || {};
    // 望都县永远排最前，其余按数量
    var names = Object.keys(dists)
      .filter(function (d) { return d && d !== '未知'; })
      .sort(function (a, b) {
        if (a === '望都县') return -1;
        if (b === '望都县') return 1;
        return dists[b] - dists[a];
      });
    var total = Object.keys(dists).reduce(function (s, k) { return s + dists[k]; }, 0);
    var html = '<button class="chip' + (state.filters.district === '' ? ' on' : '') +
      '" data-dist="">全保定<span class="n">' + total + '</span></button>';
    names.forEach(function (d) {
      html += '<button class="chip' + (state.filters.district === d ? ' on' : '') +
        '" data-dist="' + esc(d) + '">' + esc(d.replace(/[区县市]$/, '')) +
        '<span class="n">' + dists[d] + '</span></button>';
    });
    el('dists').innerHTML = html;
  }

  function renderChips() {
    renderViews();
    renderDists();
    var cats = (state.stats && state.stats.categories) || {};
    var names = Object.keys(cats).sort(function (a, b) { return cats[b] - cats[a]; });
    var html = '<button class="chip' + (state.filters.category === '' ? ' on' : '') +
      '" data-cat="">全部<span class="n">' + ((state.stats && state.stats.total) || 0) + '</span></button>';
    html += '<button class="chip' + (state.filters.starred ? ' on' : '') + '" data-star="1">收藏</button>';
    names.forEach(function (name) {
      html += '<button class="chip' + (state.filters.category === name ? ' on' : '') +
        '" data-cat="' + esc(name) + '">' + esc(name) + '<span class="n">' + cats[name] + '</span></button>';
    });
    el('cats').innerHTML = html;

    var th = '';
    HOUR_CHIPS.forEach(function (c) {
      th += '<button class="chip' + (state.filters.hours === c.v ? ' on' : '') +
        '" data-hours="' + c.v + '">' + c.label + '</button>';
    });
    el('times').innerHTML = th;
    el('times').hidden = state.filters.view === 'fresh';
  }

  function renderNotice() {
    var box = el('notice');
    var cfg = state.cfg || {};
    var hasCookie = cfg.crawl && cfg.crawl.has_cookie;
    if (!hasCookie) {
      el('notice-title').textContent = '还没配置闲鱼 Cookie';
      el('notice-body').textContent = '没有登录态抓不到数据。到设置里粘贴 Cookie 或整段「复制为 cURL」，一次就行。';
      el('notice-btn').hidden = false;
      box.hidden = false;
      return;
    }
    box.hidden = true;
  }

  function renderStrip(p) {
    var strip = el('strip');
    if (!p) { strip.hidden = true; return; }
    if (!p.running && !p.finished_ts) { strip.hidden = true; return; }
    strip.hidden = false;
    el('strip-text').textContent = p.message || p.phase || '处理中';
    var pct = p.total ? Math.round((p.done / p.total) * 100) : (p.running ? 8 : 100);
    el('strip-bar').style.width = Math.min(100, pct) + '%';
    el('strip-pct').textContent = p.total ? Math.min(100, pct) + '%' : '';
    if (!p.running && p.errors && p.errors.length) {
      el('strip-text').textContent = (p.message || '有问题') + '（有 ' + p.errors.length + ' 条错误）';
    }
  }

  function cardHtml(it, idx) {
    var pr = fmtPrice(it.price);
    var loc = localLabel(it.local_level);
    var tags = kindTag(it.kind);
    (it.categories || []).slice(0, 3).forEach(function (c) {
      tags += '<span class="tag">' + esc(c) + '</span>';
    });
    if (loc) tags += '<span class="tag' + loc.cls + '">' + loc.text + '</span>';
    var nowSec = Math.floor(Date.now() / 1000);
    var born = it.publish_ts || it.first_seen_ts;
    if (born && nowSec - born < 1800) {
      tags += '<span class="tag fresh">刚发布</span>';
    } else if (it.first_seen_ts && nowSec - it.first_seen_ts < 3600) {
      tags += '<span class="tag fresh">新</span>';
    }
    if (it.starred) tags += '<span class="tag star">已收藏</span>';
    var img = it.pic
      ? '<img class="thumb" loading="lazy" src="' + esc(it.pic) + '" alt="" onerror="this.style.visibility=&#39;hidden&#39;">'
      : '<div class="thumb"></div>';
    return '<article class="card" data-idx="' + idx + '">' + img +
      '<div class="card-main">' +
        '<h3 class="card-title">' + esc(it.title) + '</h3>' +
        '<div class="card-meta"><span class="price' + pr.cls + '">' + esc(pr.text) + '</span>' +
          '<span>' + esc(timeAgo(it.publish_ts || it.first_seen_ts)) + '</span>' +
          (it.location ? '<span>' + esc(it.location) + '</span>' : '') +
        '</div>' +
        '<div class="tags">' + tags + '</div>' +
        '<div class="card-foot"><span class="who">' + esc(it.seller || '') + '</span>' +
          '<button class="go" data-open="' + idx + '">去闲鱼</button></div>' +
      '</div></article>';
  }

  function renderList() {
    var list = el('list');
    if (!state.items.length) {
      list.innerHTML = '';
      el('empty').hidden = false;
      el('more').hidden = true;
      var hasCookie = state.cfg && state.cfg.crawl && state.cfg.crawl.has_cookie;
      var tip;
      if (!hasCookie) {
        tip = '先到设置里粘贴闲鱼 Cookie，再点右上角「刷新」抓一次。';
      } else if (state.filters.view === 'demand') {
        tip = '保定同城「求人办事」的帖子本来就很少，抓到会立刻通知你；' +
          '也可以切到「同行接单」看市场上谁在接这类单。';
      } else {
        tip = '点右上角「刷新」抓一次，或换个关键词/分类试试。';
      }
      el('empty-tip').textContent = tip;
      return;
    }
    el('empty').hidden = true;
    list.innerHTML = state.items.map(cardHtml).join('');
    el('more').hidden = state.items.length >= state.total;
  }

  /* ---------- 详情 ---------- */
  function openDetail(it) {
    var pr = fmtPrice(it.price);
    var reasons = (it.reasons || []).join(' · ');
    var html = '<div class="d-hero">' +
      (it.pic ? '<img src="' + esc(it.pic) + '" alt="">' : '<div class="thumb" style="width:96px;height:96px;border-radius:12px;background:var(--line)"></div>') +
      '<div class="d-info">' +
        '<h3 class="d-title">' + esc(it.title) + '</h3>' +
        '<div class="d-meta">' +
          '<div class="price' + pr.cls + '" style="font-size:18px">' + esc(pr.text) + '</div>' +
          '<div>' + (it.location ? esc(it.location) + ' · ' : '') + esc(it.seller || '卖家未知') + '</div>' +
          '<div>发现于 ' + esc(timeAgo(it.first_seen_ts)) + (it.publish_ts ? ' · 发布于 ' + esc(timeAgo(it.publish_ts)) : '') + '</div>' +
          '<div>匹配词：' + esc(it.keyword || '-') + '</div>' +
        '</div>' +
      '</div></div>' +
      (reasons ? '<p class="d-reasons">判定依据：' + esc(reasons) + '</p>' : '') +
      '<div class="d-actions">' +
        '<button class="btn primary" id="d-app">打开闲鱼 App</button>' +
        '<button class="btn ghost" id="d-web">网页版</button>' +
        '<button class="btn ghost" id="d-copy">复制链接</button>' +
        '<button class="btn ghost" id="d-star">' + (it.starred ? '取消收藏' : '收藏') + '</button>' +
      '</div>' +
      '<div class="verdict">' +
        '<p class="hint">判错了点一下，以后这个卖家/这种标题的帖子会自动归类：</p>' +
        '<div class="d-actions">' +
          '<button class="btn ghost" id="d-peer">这是同行</button>' +
          '<button class="btn ghost" id="d-demand">这是客户求助</button>' +
          '<button class="btn ghost" id="d-hide">不相关</button>' +
        '</div>' +
      '</div>' +
      '<p class="hint">电脑端点「打开闲鱼 App」不会跳转（电脑没有这个 App）；手机浏览器和 APK 里会直接进闲鱼对应商品页。</p>';
    el('detail-body').innerHTML = html;
    openSheet('detail');
    el('d-app').onclick = function () {
      if (/Android|iPhone|iPad|Mobile/i.test(navigator.userAgent)) {
        window.location.href = it.app_url;
      } else {
        toast('电脑端没有闲鱼 App，请用「网页版」或手机上打开');
      }
    };
    el('d-web').onclick = function () { window.open(it.url, '_blank'); };
    el('d-copy').onclick = function () {
      (navigator.clipboard ? navigator.clipboard.writeText(it.url) : Promise.reject())
        .then(function () { toast('链接已复制'); })
        .catch(function () { window.prompt('手动复制：', it.url); });
    };
    function judged(verdict) {
      return function () {
        api('/api/verdict', { method: 'POST', body: { item_id: it.item_id, verdict: verdict } })
          .then(function () {
            var label = verdict === 'peer' ? '已标为同行' :
              (verdict === 'demand' ? '已标为客户求助' : '已隐藏');
            toast(label + '，同类帖子以后自动归类');
            closeSheet('detail');
            return loadState().then(function () { return loadItems(true); });
          }).catch(function (e) { toast('标记失败：' + e.message); });
      };
    }
    el('d-peer').onclick = judged('peer');
    el('d-demand').onclick = judged('demand');
    el('d-hide').onclick = judged('hide');

    el('d-star').onclick = function () {
      api('/api/star', { method: 'POST', body: { item_id: it.item_id } }).then(function (d) {
        it.starred = d.starred;
        toast(d.starred ? '已收藏' : '已取消收藏');
        closeSheet('detail');
        loadItems(true);
      }).catch(function (e) { toast(e.message); });
    };
  }

  /* ---------- 弹层 ---------- */
  function openSheet(name) {
    el('mask').hidden = false;
    el('sheet-' + name).hidden = false;
    document.body.style.overflow = 'hidden';
  }
  function closeSheet(name) {
    el('sheet-' + name).hidden = true;
    var anyOpen = !el('sheet-detail').hidden || !el('sheet-settings').hidden;
    if (!anyOpen) {
      el('mask').hidden = true;
      document.body.style.overflow = '';
    }
  }

  /* ---------- 筛私信 ---------- */
  var VERDICT_LABEL = { real: '真客户', unknown: '待人工看', risky: '有风险', spam: '垃圾/擦边' };

  // 微信/闲鱼复制出来的聊天记录常是「昵称 10:23」+ 内容多行，这里先拆成一条一条
  var TIME_LINE = /(\d{1,2}:\d{2}|昨天|前天|星期[一二三四五六日天]|\d+月\d+日|\d+分钟前)/;

  function splitMessages(raw) {
    var out = [], cur = [];
    raw.split('\n').forEach(function (line) {
      var t = line.trim();
      if (!t) { if (cur.length) { out.push(cur.join(' ')); cur = []; } return; }
      if (TIME_LINE.test(t) && t.length < 24 && !/[，。？?！!]/.test(t)) {
        if (cur.length) { out.push(cur.join(' ')); cur = []; }
        return;   // 「昵称 10:23」这种头行不进正文
      }
      cur.push(t);
    });
    if (cur.length) out.push(cur.join(' '));
    return out.length ? out : [raw.trim()];
  }

  function checkMessages() {
    var text = el('m-text').value.trim();
    if (!text) { toast('先粘贴几条消息'); return; }
    try { localStorage.setItem('fish_msgs', text); } catch (e) { /* 忽略 */ }
    var merged = splitMessages(text).join('\n');
    if (merged.split('\n').length !== text.split('\n').length) {
      el('m-text').value = merged;
    }
    api('/api/message/check', { method: 'POST', body: { text: merged } }).then(function (d) {
      var s = d.summary || {};
      el('m-summary').textContent = '真客户 ' + (s.real || 0) + ' · 待看 ' + (s.unknown || 0) +
        ' · 有风险 ' + (s.risky || 0) + ' · 垃圾 ' + (s.spam || 0) +
        '（已经在上面按「该不该理」排好序）';
      el('m-result').innerHTML = (d.results || []).map(function (r) {
        return '<div class="msg ' + r.verdict + '">' +
          '<div class="m-top"><span class="tag kind-' +
            (r.verdict === 'real' ? 'demand' : (r.verdict === 'spam' ? 'lead' : 'supply')) + '">' +
            (VERDICT_LABEL[r.verdict] || r.verdict) + '</span>' +
            '<span class="hint" style="margin:0">分数 ' + r.score + '</span></div>' +
          '<div class="m-text">' + esc(r.text) + '</div>' +
          '<div class="m-why">' + esc((r.reasons || []).join('；') || '无明显特征') +
            (r.verdict === 'risky' ? '<br>建议：只在平台内下单，别加微信、别先转账。' : '') + '</div>' +
        '</div>';
      }).join('');
    }).catch(function (e) { toast('筛失败：' + e.message); });
  }

  /* ---------- 设置 ---------- */
  function openSettings() {
    var cfg = state.cfg || {};
    var s = cfg.search || {};
    var lf = cfg.local_filter || {};
    el('f-cookie').value = '';
    el('cookie-state').textContent = (cfg.crawl && cfg.crawl.has_cookie)
      ? '已配置（' + cfg.crawl.cookie_length + ' 字符），重新粘贴可覆盖'
      : '未配置';
    el('f-keywords').value = (s.keywords || []).join('\n');
    var region = s.region || {};
    el('f-province').value = region.province || '';
    el('f-city').value = region.city || '';
    el('f-area').value = region.area || '';
    el('f-county').value = (lf.county_aliases || []).join('、');
    el('f-city-alias').value = (lf.city_aliases || []).join('、');
    el('f-require-local').value = lf.require_local ? '1' : '0';
    el('f-age').value = s.max_age_hours || 96;
    el('f-rows').value = s.rows_per_page || 20;
    el('f-pages').value = s.max_pages || 3;
    el('f-interval').value = s.interval_seconds || 1.5;
    el('f-gps').value = s.gps || '';
    var w = cfg.watch || {};
    el('f-watch').checked = !!w.enabled;
    el('f-watch-interval').value = Math.round((w.interval_seconds || 180) / 60);
    var v = (cfg.app && cfg.app.version) || '0.1.0';
    el('foot-meta').textContent = '本地版 v' + v + ' · 数据只在本机 data/ 目录，不上传任何服务器';
    openSheet('settings');
  }

  function saveSettings() {
    var kws = el('f-keywords').value.split('\n').map(function (x) { return x.trim(); })
      .filter(function (x) { return x.length > 0; });
    var county = el('f-county').value.split(/[、,，\s]+/).filter(Boolean);
    var city = el('f-city-alias').value.split(/[、,，\s]+/).filter(Boolean);
    var watchOn = el('f-watch').checked;
    var watchMin = Math.max(1, Number(el('f-watch-interval').value) || 3);
    var patch = {
      search: {
        keywords: kws,
        max_age_hours: Number(el('f-age').value) || 0,
        rows_per_page: Number(el('f-rows').value) || 20,
        max_pages: Number(el('f-pages').value) || 1,
        interval_seconds: Number(el('f-interval').value) || 1.5,
        gps: el('f-gps').value.trim(),
        region: {
          province: el('f-province').value.trim(),
          city: el('f-city').value.trim(),
          area: el('f-area').value.trim()
        }
      },
      watch: { enabled: watchOn, interval_seconds: watchMin * 60 },
      local_filter: {
        county_aliases: county.length ? county : ['望都'],
        city_aliases: city.length ? city : ['保定'],
        require_local: el('f-require-local').value === '1'
      }
    };
    api('/api/settings', { method: 'POST', body: { patch: patch } }).then(function () {
      return api('/api/watch', { method: 'POST', body: {
        enabled: watchOn, interval_seconds: watchMin * 60 } });
    }).then(function () {
      toast('已保存');
      closeSheet('settings');
      return loadState().then(function () { return loadItems(true); });
    }).catch(function (e) { toast('保存失败：' + e.message); });
  }

  function importCookie() {
    var text = el('f-cookie').value.trim();
    if (!text) { toast('先粘贴内容'); return; }
    api('/api/cookie', { method: 'POST', body: { text: text } }).then(function (d) {
      el('f-cookie').value = '';
      el('cookie-state').textContent = '已配置（' + d.cookie_length + ' 字符）';
      toast('Cookie 已保存' + (d.note ? '｜' + d.note : ''));
      return loadState();
    }).catch(function (e) { toast('导入失败：' + e.message); });
  }

  /* ---------- 抓取 ---------- */
  function doRefresh() {
    var btn = el('btn-refresh');
    btn.disabled = true;
    api('/api/refresh', { method: 'POST', body: {} }).then(function (d) {
      if (!d.started) { toast(d.reason || '已经在抓了'); btn.disabled = false; return; }
      toast('开始抓取…');
      startPoll();
    }).catch(function (e) {
      btn.disabled = false;
      toast('抓取启动失败：' + e.message);
    });
  }

  function startPoll() {
    if (state.polling) return;
    el('btn-refresh').disabled = true;
    state.polling = setInterval(function () {
      api('/api/status').then(function (p) {
        renderStrip(p);
        if (!p.running) {
          clearInterval(state.polling);
          state.polling = null;
          el('btn-refresh').disabled = false;
          toast(p.message || '抓取结束');
          loadState().then(function () { return loadItems(true); });
          setTimeout(function () {
            if (!state.polling) el('strip').hidden = true;
          }, 4000);
        }
      }).catch(function () {
        clearInterval(state.polling);
        state.polling = null;
        el('btn-refresh').disabled = false;
      });
    }, 900);
  }

  /* ---------- 事件绑定 ---------- */
  function bind() {
    el('btn-refresh').onclick = doRefresh;
    el('btn-settings').onclick = openSettings;
    if (NATIVE && NATIVE.login) {
      ['btn-login', 'empty-login', 'notice-login'].forEach(function (id) {
        el(id).hidden = false;
        el(id).onclick = function () {
          try { NATIVE.login(); } catch (e) { toast('打不开登录页：' + e); }
        };
      });
    }
    el('btn-msg').onclick = function () {
      try {
        var last = localStorage.getItem('fish_msgs');
        if (last && !el('m-text').value) el('m-text').value = last;
      } catch (e) { /* 忽略 */ }
      openSheet('msg');
    };
    el('btn-check').onclick = checkMessages;
    el('notice-btn').onclick = openSettings;
    el('empty-btn').onclick = openSettings;
    el('btn-cookie').onclick = importCookie;
    el('btn-save').onclick = saveSettings;
    el('btn-test-notify').onclick = function () {
      notify('望都同城 · 测试通知', '通知是通的。抓到望都/保定新帖时会这样提醒你。', 'test');
      toast('已发一条测试通知');
    };
    el('btn-export').onclick = function () {
      if (NATIVE) {
        api('/api/export').then(function (d) { toast('已导出 ' + d.rows + ' 条：' + d.path); })
          .catch(function (e) { toast('导出失败：' + e.message); });
        return;
      }
      window.location.href = '/api/export';
    };
    el('mask').onclick = function () { closeSheet('detail'); closeSheet('settings'); };
    document.querySelectorAll('[data-close]').forEach(function (b) {
      b.onclick = function () { closeSheet(b.getAttribute('data-close')); };
    });
    el('btn-more').onclick = function () { loadItems(false); };

    var timer = null;
    el('q').addEventListener('input', function () {
      el('q-clear').hidden = !el('q').value;
      clearTimeout(timer);
      timer = setTimeout(function () {
        state.filters.q = el('q').value.trim();
        loadItems(true);
      }, 300);
    });
    el('q-clear').onclick = function () {
      el('q').value = '';
      el('q-clear').hidden = true;
      state.filters.q = '';
      loadItems(true);
    };

    el('cats').addEventListener('click', function (ev) {
      var b = ev.target.closest('.chip');
      if (!b) return;
      if (b.hasAttribute('data-star')) {
        state.filters.starred = !state.filters.starred;
      } else {
        state.filters.category = b.getAttribute('data-cat') || '';
      }
      renderChips();
      loadItems(true);
    });

    el('dists').addEventListener('click', function (ev) {
      var b = ev.target.closest('.chip');
      if (!b) return;
      state.filters.district = b.getAttribute('data-dist') || '';
      renderChips();
      loadItems(true);
    });

    el('views').addEventListener('click', function (ev) {
      var b = ev.target.closest('.chip');
      if (!b) return;
      state.filters.view = b.getAttribute('data-view') || 'fresh';
      renderChips();
      loadItems(true);
    });

    el('times').addEventListener('click', function (ev) {
      var b = ev.target.closest('.chip');
      if (!b) return;
      state.filters.hours = Number(b.getAttribute('data-hours'));
      renderChips();
      loadItems(true);
    });

    el('list').addEventListener('click', function (ev) {
      var openBtn = ev.target.closest('[data-open]');
      var card = ev.target.closest('.card');
      if (!card) return;
      var idx = Number((openBtn || card).getAttribute('data-open') || card.getAttribute('data-idx'));
      var it = state.items[idx];
      if (!it) return;
      ev.preventDefault();
      openDetail(it);
    });

    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') { closeSheet('detail'); closeSheet('settings'); }
    });
  }

  var lastFinished = 0;
  var notified = {};

  function notify(title, body, itemId) {
    try {
      if (NATIVE && NATIVE.notify) {
        NATIVE.notify(title, body, itemId || '');
        return;
      }
      if (window.Notification && Notification.permission === 'granted') {
        var n = new Notification(title, { body: body, tag: itemId || String(Date.now()) });
        n.onclick = function () {
          window.focus();
          var it = state.items.filter(function (x) { return x.item_id === itemId; })[0];
          if (it) openDetail(it);
        };
      }
    } catch (e) { /* 通知失败不影响主流程 */ }
  }

  // 新帖提醒：只看「刚发布」且不是引流帖的
  function notifyFresh() {
    api('/api/items?sort=publish&minutes=30&limit=20').then(function (d) {
      var nowSec = Math.floor(Date.now() / 1000);
      var fresh = (d.items || []).filter(function (it) {
        if (it.kind === 'lead' || notified[it.item_id]) return false;
        var born = it.publish_ts || it.first_seen_ts || 0;
        return nowSec - born < 1800;
      });
      fresh.slice(0, 3).forEach(function (it) {
        notified[it.item_id] = 1;
        notify('望都新帖 · ' + (KIND_LABEL[it.kind] || '同城'),
          (it.title || '').slice(0, 40) + (it.location ? '（' + it.location + '）' : ''),
          it.item_id);
      });
    }).catch(function () { /* 忽略 */ });
  }

  // 空闲时也盯着状态：自动轮询抓到新帖就悄悄刷新列表
  function startIdlePoll() {
    setInterval(function () {
      if (state.polling) return;
      api('/api/status').then(function (p) {
        if (!p.finished_ts || p.finished_ts <= lastFinished) return;
        lastFinished = p.finished_ts;
        var added = p.result && p.result.added;
        loadState().then(function () { return loadItems(true); });
        if (added) toast('自动抓到 ' + added + ' 条新帖');
        notifyFresh();
      }).catch(function () { /* 忽略 */ });
    }, 10000);
  }

  // 通知点击后回到对应帖子（APK 里通知会带 item_id）
  window.__openItemById = function (id) {
    if (!id) return;
    api('/api/item?item_id=' + encodeURIComponent(id)).then(function (d) {
      if (d.item) openDetail(d.item);
    }).catch(function () { /* 忽略 */ });
  };

  function boot() {
    bind();
    try {
      if (NATIVE && NATIVE.pendingItem) {
        var pid = NATIVE.pendingItem();
        if (pid) setTimeout(function () { window.__openItemById(pid); }, 1200);
      }
    } catch (e) { /* 忽略 */ }
    if (!NATIVE && window.Notification && Notification.permission === 'default') {
      setTimeout(function () { Notification.requestPermission(); }, 1500);
    }
    loadState().then(function () {
      lastFinished = (state.progress && state.progress.finished_ts) || 0;
      startIdlePoll();
      return loadItems(true);
    }).then(function () {
      if (state.cfg && state.cfg.crawl && state.cfg.crawl.has_cookie && state.stats && state.stats.total === 0) {
        toast('已配置 Cookie，点右上角「刷新」抓第一次');
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
