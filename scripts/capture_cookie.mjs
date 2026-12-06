// 登录闲鱼 -> 自动抓 Cookie -> 用真实请求验证登录态 -> 写入本地程序
// 用法：node scripts/capture_cookie.mjs [--timeout 300] [--keep-open] [--data-dir data] [--api http://127.0.0.1:8787]
import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

const argv = process.argv.slice(2);
function arg(name, def) {
  const i = argv.indexOf('--' + name);
  if (i < 0) return def;
  const v = argv[i + 1];
  return v && !v.startsWith('--') ? v : true;
}
const TIMEOUT = Number(arg('timeout', 300));
const KEEP_OPEN = Boolean(arg('keep-open', false));
const PORT = Number(arg('port', 9333));
const DATA_DIR = String(arg('data-dir', process.env.FISH_MSGET_DATA || 'data'));
const API = String(arg('api', 'http://127.0.0.1:8787'));

const BROWSERS = [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe'
];
const browser = BROWSERS.find(p => existsSync(p));
if (!browser) {
  console.error('没找到 Edge/Chrome，请改用「复制为 cURL」方式手动导入 Cookie。');
  process.exit(2);
}

const profile = path.resolve(DATA_DIR, 'browser-profile');
mkdirSync(profile, { recursive: true });
mkdirSync(path.resolve(DATA_DIR, 'raw'), { recursive: true });

console.log('启动浏览器：' + browser);
console.log('配置目录：' + profile + '（登录一次会记住，下次免登录）');
console.log('');
console.log('>>> 请在浏览器窗口里登录闲鱼（手机扫码最快），登录后随便搜一个词。');
console.log('>>> 检测到可用登录态会自动保存并关闭浏览器。');
console.log('');

const child = spawn(browser, [
  '--user-data-dir=' + profile,
  '--remote-debugging-port=' + String(PORT),
  '--remote-allow-origins=*',
  '--no-first-run',
  '--no-default-browser-check',
  'https://www.goofish.com/search?q=' + encodeURIComponent('上门喂猫')
], { stdio: 'ignore' });

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}

async function connect() {
  for (let i = 0; i < 40; i++) {
    try {
      const list = await getJSON('http://127.0.0.1:' + PORT + '/json/list');
      const page = list.find(t => t.type === 'page');
      const version = await getJSON('http://127.0.0.1:' + PORT + '/json/version');
      return { page, browserWs: version.webSocketDebuggerUrl };
    } catch (e) {
      await sleep(500);
    }
  }
  throw new Error('连不上浏览器调试端口');
}

class Cdp {
  constructor(wsUrl) { this.wsUrl = wsUrl; this.id = 0; this.pending = new Map(); }
  async open() {
    this.ws = new WebSocket(this.wsUrl);
    await new Promise((res, rej) => { this.ws.onopen = res; this.ws.onerror = rej; });
    this.ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) { this.pending.get(msg.id)(msg); this.pending.delete(msg.id); }
    };
    return this;
  }
  send(method, params = {}) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise(res => this.pending.set(id, res));
  }
  close() { try { this.ws.close(); } catch (e) { /* ignore */ } }
}

const targets = await connect();
const page = await new Cdp(targets.page.webSocketDebuggerUrl).open();
const browserCdp = targets.browserWs ? await new Cdp(targets.browserWs).open() : null;

async function allCookies() {
  for (const cdp of [browserCdp, page]) {
    if (!cdp) continue;
    const r = await cdp.send('Storage.getCookies', {});
    if (r && r.result && r.result.cookies) return r.result.cookies;
  }
  return [];
}

function md5(s) {
  return crypto.createHash('md5').update(s, 'utf8').digest('hex');
}

// 用真的搜索请求验证登录态：只有返回 SUCCESS 才算拿到了能用的 Cookie
async function probe(cookieStr, ua) {
  const t = Date.now();
  const data = {
    pageNumber: 1, keyword: '上门喂养', fromFilter: false, rowsPerPage: 10,
    sortValue: 'desc', sortField: 'create', customDistance: '', gps: '',
    propValueStr: {}, customGps: '', searchReqFromPage: 'pcSearch',
    extraFilterValue: '{}', userPositionJson: '{}'
  };
  const dataStr = JSON.stringify(data);
  const raw = (cookieStr.match(/_m_h5_tk=([^;]+)/) || [])[1] || '';
  const token = raw.split('_')[0];
  const sign = md5(token + '&' + t + '&34839810&' + dataStr);
  const url = 'https://h5api.m.goofish.com/h5/mtop.taobao.idlemtopsearch.pc.search/1.0/'
    + '?jsv=2.7.2&appKey=34839810&t=' + t + '&sign=' + sign
    + '&v=1.0&type=originaljson&accountSite=xianyu&dataType=json&sessionOption=AutoLoginOnly'
    + '&data=' + encodeURIComponent(dataStr);
  try {
    const r = await fetch(url, {
      headers: {
        Cookie: cookieStr,
        'User-Agent': ua || 'Mozilla/5.0',
        Accept: 'application/json',
        Referer: 'https://www.goofish.com/'
      }
    });
    const text = await r.text();
    let j = {};
    try { j = JSON.parse(text); } catch (e) { return { ok: false, ret: 'BAD_JSON', items: 0, text }; }
    const ret = (j.ret && j.ret[0]) || '';
    const ok = String(ret).toUpperCase().startsWith('SUCCESS');
    const rows = (((j.data || {}).resultList) || []);
    const sample = rows.slice(0, 3).map(row => {
      const ex = (((row.data || {}).item || {}).main || {}).exContent || {};
      return { title: ex.title, price: ex.soldPrice, city: ex.city, itemId: ex.itemId };
    });
    return { ok, ret, items: rows.length, sample, payload: j };
  } catch (e) {
    return { ok: false, ret: 'NETWORK: ' + String(e).slice(0, 80), items: 0 };
  }
}

const started = Date.now();
let lastRet = '';
let cookieStr = '';
let ua = '';
let verified = null;
let tries = 0;

while (Date.now() - started < TIMEOUT * 1000) {
  tries++;
  const cookies = (await allCookies()).filter(c => String(c.domain || '').includes('goofish.com'));
  cookieStr = cookies.filter(c => c.name && c.value).map(c => c.name + '=' + c.value).join('; ');
  if (!ua) {
    try {
      const r = await page.send('Runtime.evaluate', { expression: 'navigator.userAgent', returnByValue: true });
      ua = (r.result && r.result.result && r.result.result.value) || '';
    } catch (e) { /* ignore */ }
  }

  if (cookies.length >= 5 && cookieStr.indexOf('_m_h5_tk') >= 0) {
    const p = await probe(cookieStr, ua);
    lastRet = p.ret;
    if (p.ok) { verified = p; break; }
    if (/USER_VALIDATE|滑块|captcha/i.test(p.ret)) {
      process.stdout.write('\r  被风控拦了，请在浏览器里拖一下滑块（拖完会自动继续）…            ');
    } else {
      process.stdout.write('\r  已有 ' + cookies.length + ' 个 Cookie，接口返回：' + p.ret.slice(0, 40) + '（等待中…）        ');
    }
  } else {
    process.stdout.write('\r  已看到 ' + cookies.length + ' 个 Cookie，等待登录…          ');
  }
  await sleep(4000);
}

console.log('');
if (!cookieStr) {
  console.error('超过 ' + TIMEOUT + ' 秒没拿到任何 goofish Cookie，放弃。');
  page.close(); if (browserCdp) browserCdp.close();
  if (!KEEP_OPEN) { try { child.kill(); } catch (e) {} }
  process.exit(1);
}

if (!verified) {
  console.error('拿到 ' + cookieStr.length + ' 个字符的 Cookie，但真实请求没通过：' + (lastRet || '未知'));
  console.error('多半是还没登录（或触发了风控）。可以再跑一次，登录后等列表出来再等几秒。');
  const importAnyway = Boolean(arg('force', false));
  if (!importAnyway) {
    page.close(); if (browserCdp) browserCdp.close();
    if (!KEEP_OPEN) { try { child.kill(); } catch (e) {} }
    process.exit(3);
  }
}

if (verified) {
  console.log('登录态验证通过：搜索返回 ' + verified.items + ' 条，样例：');
  verified.sample.forEach(s => console.log('  · ' + s.title + ' | ' + (s.price || '-') + ' | ' + (s.city || '-')));
  try {
    const rawPath = path.resolve(DATA_DIR, 'raw', 'capture-probe-' + Date.now() + '.json');
    writeFileSync(rawPath, JSON.stringify(verified.payload, null, 1), 'utf8');
    console.log('原始响应已留档：' + rawPath);
  } catch (e) { /* ignore */ }
}

let imported = false;
try {
  const resp = await fetch(API + '/api/cookie', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: cookieStr, user_agent: ua })
  });
  const data = await resp.json();
  if (data && data.ok) { imported = true; console.log('已写入正在运行的程序（' + API + '）'); }
} catch (e) { /* 程序没开着，退回写文件 */ }

if (!imported) {
  const cfgPath = path.resolve(DATA_DIR, 'config.json');
  let cfg = {};
  if (existsSync(cfgPath)) {
    try { cfg = JSON.parse(readFileSync(cfgPath, 'utf8')); } catch (e) { cfg = {}; }
  }
  cfg.crawl = cfg.crawl || {};
  cfg.crawl.cookie = cookieStr;
  if (ua) cfg.crawl.user_agent = ua;
  mkdirSync(path.dirname(cfgPath), { recursive: true });
  writeFileSync(cfgPath, JSON.stringify(cfg, null, 2), 'utf8');
  console.log('已写入配置文件：' + cfgPath);
}

page.close(); if (browserCdp) browserCdp.close();
if (!KEEP_OPEN) {
  console.log('浏览器即将关闭（登录态已保存在 ' + profile + '，下次打开免登录）');
  await sleep(1500);
  try { child.kill(); } catch (e) {}
}
console.log('完成。');
process.exit(verified ? 0 : 3);
