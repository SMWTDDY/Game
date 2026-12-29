'use strict';

// The caller supplies a local job and a trusted output directory. Game files
// remain data in Node. Only an offline, sandboxed browser frame runs them.
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { chromium } = require('playwright');
const rhythm = require('./agents/rhythm.cjs');
const vision = require('./agents/vision.cjs');
const controllers = new Map([
  ['udcave', vision], ['fromtwosides', vision],
  ['pakupaku', require('./agents/corridor.cjs')],
  ['bridge', require('./agents/bridge.cjs')],
  ['tappump', require('./agents/pump2.cjs')],
  ['orbitman', require('./agents/orbitvision.cjs')]
]);
const engines = new Map([
  ['1.0.2', ['bundle.js','369a482a5341968f66c8f3df31a8fbdf4e39b92aa49b536faaa11d12d10ce6d2']],
  ['1.1.1', ['bundle-1.1.1.js','3cb200a6e7d8f191562c8c5e91e9395fbe9098b4f335f2ee6233f03f0b4a25b1']]
]);
const cloneHash = '43e8e3a411bc763300082c0cefe036ef344cd5fb840b6649d878338a3ec2bc02';
const MAX_OUTPUT = 96 * 1024 * 1024;
const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; base-uri 'none'; form-action 'none'; connect-src 'none'; worker-src 'none'; object-src 'none'; frame-src 'none'";
const shell = '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="' + CSP + '"><style>body{margin:0}</style><body></body>';

function check(value, message) {
  if (!value) throw Error(message);
}
function smallFile(file, max) {
  const stat = fs.statSync(file);
  check(stat.isFile() && stat.size > 0 && stat.size <= max, 'Bad input size');
  return fs.readFileSync(file);
}
function code(root, folder, name, hash, max) {
  check(/^[a-zA-Z0-9_.-]{1,140}\.js$/.test(name), 'Bad input filename');
  const dir = path.join(root, folder);
  const filename = fs.realpathSync(path.join(dir,name));
  check(path.dirname(filename) === dir, 'Game or engine path escaped its folder');
  const data = smallFile(filename, max);
  check(typeof hash === 'string' && createHash('sha256').update(data).digest('hex') === hash.toLowerCase(), 'Input checksum mismatch');
  return data.toString('utf8');
}
function load(data, file) {
  const root = fs.realpathSync(data);
  const { game, runs, out } = JSON.parse(smallFile(file,128*1024).toString('utf8').replace(/^\uFEFF/,''));
  check(path.isAbsolute(out), 'Expected absolute output directory');
  check(Array.isArray(runs) && runs.length > 0 && runs.length <= 64, 'Expected 1 to 64 runs');
  const slug = game.slug || game.id;
  check(typeof slug === 'string' && /^[a-zA-Z0-9_-]{1,100}$/.test(slug), 'Bad game ID');
  for (const {policy,limit,capture} of runs) {
    check(Number.isSafeInteger(limit) && limit >= 1 && limit <= 18000, 'Expected 1 to 18000 ticks');
    check(Number.isInteger(policy) && policy >= -1 && policy <= 2147483647, 'Bad policy');
    check(capture === undefined || typeof capture === 'boolean', 'Bad capture flag');
    if (policy === -1) check(controllers.has(slug), 'No specialized agent for this game');
  }
  const spec = engines.get(game.engine || '1.0.2');
  check(spec, 'Unsupported engine');
  const clone = code(root, 'engine', 'clone.js', cloneHash, 1024*1024);
  const engine = code(root, 'engine', ...spec, 1024*1024);
  check(typeof game.file === 'string' && /^games[\\/]/.test(game.file) && game.sha256, 'Expected pinned game in games/');
  const script = code(root, 'games', game.file.slice(6), game.sha256, 192*1024);
  check(!/\b(?:sss|playMml|stopMml|bgmMml|playBgm|playMusic|mml|music|Audio|AudioContext|audioFiles)\b|data:audio/i.test(script), 'Game includes embedded music or audio calls');
  return {slug, runs, out, source:'var module={};\n'+clone+'\n;\n'+engine+'\n;\n'+script};
}

async function openBrowser() {
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) =>
    /^(SYSTEMROOT|WINDIR|TEMP|TMP|TMPDIR|LOCALAPPDATA|APPDATA|USERPROFILE|PROGRAMFILES(\(X86\))?|PROGRAMDATA|PATH|LANG|HOME|XDG_RUNTIME_DIR|LD_LIBRARY_PATH)$/i.test(k)));
  const edge = path.join(process.env['ProgramFiles(x86)']||'', 'Microsoft/Edge/Application/msedge.exe');
  const executablePath = process.platform==='win32' && path.isAbsolute(edge) && fs.existsSync(edge) ? edge : undefined;
  return chromium.launch({
    headless:true, chromiumSandbox:true, executablePath, env, timeout:18000,
    ignoreDefaultArgs:['--disable-popup-blocking','--disable-ipc-flooding-protection','--enable-unsafe-swiftshader'],
    args:['--disable-gpu','--disable-background-networking','--disable-sync','--mute-audio',
      '--no-first-run','--disable-extensions','--host-resolver-rules=MAP * ~NOTFOUND',
      '--force-webrtc-ip-handling-policy=disable_non_proxied_udp','--js-flags=--max-old-space-size=128']
  });
}

// Runs entirely in an opaque-origin iframe. Dispatch only DOM events and
// use the game's normal update loop. Never touch the OS cursor or keyboard.
async function initialize({slug, policy, limit, capture}) {
  if (typeof onLoad !== 'function' || typeof update !== 'function') throw Error('Cannot initialize game');
  let reason, now = 0, frame, held = false, prev = {}, n = 0, score = 0;
  for (const [name,result] of [['end','loss'], ['complete','win'], ['rewind','rewind']]) {
    const fn = window[name];
    window[name] = (...args) => { reason = reason || result; return fn?.(...args); };
  }
  window.sss = {};
  window.requestAnimationFrame = cb => { frame=cb; return 1; };
  Object.defineProperty(performance,'now',{value:()=>now});
  window.options = {...(window.options||{}), isSoundEnabled:false, isPlayingBgm:false, theme:'simple', isCapturing:false};
  // The engine caches letters and sprites as asynchronously decoded images.
  // Wait for every new batch so fast-forward never drops the first sprites.
  const src = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype,'src');
  const pending = [];
  Object.defineProperty(HTMLImageElement.prototype,'src',{
    get:src.get,
    set(value) {
      src.set.call(this,value);
      if (String(value).startsWith('data:image/png')) pending.push(this.decode());
    }
  });
  onLoad();
  if (pending.length) await Promise.all(pending.splice(0));
  const canvas = document.querySelector('canvas');
  const {width,height} = canvas;
  if (!width || !height || width>512 || height>512) throw Error('Unsupported canvas');
  const bounds = canvas.getBoundingClientRect();
  function step(x,y,press) {
    const init = {clientX:bounds.x+bounds.width*x, clientY:bounds.y+bounds.height*y, bubbles:true, buttons:press?1:0};
    document.dispatchEvent(new MouseEvent('mousemove',init));
    if (held !== press) {
      document.dispatchEvent(new MouseEvent(press?'mousedown':'mouseup',init));
      held = press;
    }
    now += 1000/60;
    frame(now);
  }
  for (let i=0; i<32; i++) {
    step(.5,.5,false);
    if (pending.length) await Promise.all(pending.splice(0));
  }
  reason = null;
  step(.5,.5,true);
  if (pending.length) await Promise.all(pending.splice(0));
  if (window.ticks !== 0) throw Error('Start failed');
  const pixels = policy===-1 || (policy>=43 && policy%3!==0);
  const ctx = pixels ? canvas.getContext('2d',{willReadFrequently:true}) : null;
  window.advance = async () => {
    const milestones = [], frames = [], stop = Math.min(n+(capture?48:180),limit);
    while (!reason && n < stop) {
      const rgba = ctx?.getImageData(0,0,width,height).data;
      const action = window.playAgent({n,id:slug,width,height,rgba,prev,policy});
      prev = action.mem;
      step(action.x,action.y,!!action.down);
      if (pending.length) await Promise.all(pending.splice(0));
      n++;
      if (score !== Math.floor(window.score)) {
        score = Math.floor(window.score);
        milestones.push([n,score]);
      }
      if (capture && (n%2===0 || reason || n===limit)) {
        if (canvas.width!==width || canvas.height!==height) throw Error('Canvas resized');
        frames.push(canvas.toDataURL('image/png').slice(22));
      }
    }
    if (!reason && window.ticks !== n) throw Error('Incomplete game update');
    return {ticks:n, score, status:reason || (n===limit?'cap':null), milestones, frames};
  };
  return {title:String(document.title || slug).slice(0,90), width, height};
}

async function play(context, job, index, budget) {
  const {slug, source, runs, out} = job;
  const {policy, limit, capture} = runs[index];
  const origin = 'https://arcade.invalid/';
  const wrapper = '<!doctype html><body style="margin:0"><iframe sandbox="allow-scripts" width="440" height="440" style="border:0" src="/game"></iframe>';
  await context.route('**/*', route => {
    const url = route.request().url();
    if (url!==origin && url!==origin+'game') return route.abort();
    const parent = url===origin;
    return route.fulfill({contentType:'text/html',body:parent ? wrapper : shell,
      headers:{'Content-Security-Policy':parent ? "default-src 'none'; frame-src 'self'; style-src 'unsafe-inline'" : CSP+"; sandbox allow-scripts"}});
  });
  if (context.routeWebSocket) await context.routeWebSocket('**/*', ws => ws.close());
  await context.addInitScript(() => {
    for (const key of ['Audio','AudioContext','webkitAudioContext','OfflineAudioContext','speechSynthesis','RTCPeerConnection','webkitRTCPeerConnection']) {
      Object.defineProperty(window,key,{value:undefined,configurable:false,writable:false});
    }
  });
  const page = await context.newPage();
  context.on('page', p => { if (p!==page) p.close().catch(()=>{}); });
  page.on('dialog', d => d.dismiss().catch(()=>{}));
  page.on('download', d => d.cancel().catch(()=>{}));
  page.setDefaultTimeout(8000);
  await page.goto(origin);
  const frame = page.frames()[1];
  check(frame, 'Missing game iframe');
  const agent = policy===-1 ? controllers.get(slug) : rhythm;
  await frame.addScriptTag({content:source+'\n;\nwindow.playAgent=('+agent.toString()+');'});
  const info = await frame.evaluate(initialize,{slug,policy,limit,capture:!!capture});
  const {title,width,height} = info;
  check(typeof title==='string' && title.length <= 90, 'Invalid title');
  check([width,height].every(v=>Number.isInteger(v) && v>0 && v<=512), 'Invalid dimensions');
  const name = capture ? index+'.frames' : '';
  const fd = capture ? fs.openSync(path.join(out,name),'wx') : null;
  const milestones = [];
  let last = 0;
  try {
    for (;;) {
      const {ticks,score,status,milestones:marks,frames} = await frame.evaluate(()=>window.advance());
      check(Number.isInteger(ticks) && ticks>last && ticks<=limit && ticks-last<=(capture?48:180), 'Invalid tick');
      check(Number.isSafeInteger(score) && Array.isArray(marks) && marks.length<=ticks-last, 'Invalid score');
      for (const mark of marks) {
        check(Array.isArray(mark) && mark.length===2 && mark.every(Number.isSafeInteger) && mark[0]>last && mark[0]<=ticks, 'Invalid milestone');
        milestones.push(mark);
      }
      check(Array.isArray(frames) && frames.length===(capture ? Math.ceil((ticks-last)/2) : 0), 'Invalid frame count');
      for (const png of frames) {
        check(typeof png==='string' && png.length<=1500000 && png.startsWith('iVBORw0KGgo') && /^[a-zA-Z0-9+/]+=*$/.test(png), 'Bad PNG');
        const head = Buffer.from(png.slice(0,32),'base64');
        check(head.readUInt32BE(16)===width && head.readUInt32BE(20)===height,'Bad PNG dimensions');
        budget.bytes += png.length + 1;
        check(budget.bytes <= MAX_OUTPUT, 'Frame budget exceeded');
        fs.writeFileSync(fd,png+'\n');
      }
      last = ticks;
      if (status !== null) {
        check(['loss','cap','win','rewind'].includes(status) && (status!=='cap'||ticks===limit), 'Invalid game result');
        return {info:{title,width,height}, result:{policy,ticks,score,status,milestones,frames:name,fps:30,tick_base:1}};
      }
    }
  } finally {
    if (fd!==null) fs.closeSync(fd);
  }
}

async function main() {
  const opt = key => process.argv[process.argv.indexOf(key)+1];
  const job = load(opt('--data'),opt('--job'));
  fs.mkdirSync(job.out,{recursive:true});
  const browser = await openBrowser(), budget = {bytes:0}, results = [];
  let info;
  try {
    for (const [index,run] of job.runs.entries()) {
      const context = await browser.newContext({acceptDownloads:false,offline:true,serviceWorkers:'block',
        permissions:[],viewport:{width:440,height:440}});
      let timer;
      try {
        const deadline = new Promise((_,reject) => {
          timer = setTimeout(()=>reject(Error('Game deadline exceeded')),Math.min(45000,12000+run.limit*3));
        });
        const r = await Promise.race([play(context,job,index,budget), deadline]);
        if (info) check(info.width===r.info.width && info.height===r.info.height, 'Dimensions changed');
        info = r.info;
        results.push(r.result);
      } finally {
        clearTimeout(timer);
        await context.close();
      }
    }
    fs.writeFileSync(path.join(job.out,'result.json'),JSON.stringify({...info,results}),{flag:'wx'});
  } finally {
    await browser.close();
  }
}

if (require.main===module) main().catch(error => {
  console.error(String(error.message).replace(/[\u0000-\u001f]/g,' ').slice(0,380));
  process.exitCode=1;
});
