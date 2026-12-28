// Private Chromium profile and DevTools pipe. No debug listener or token on argv.
const fs = require('node:fs');
const { spawn, spawnSync } = require('node:child_process');
const net = require('node:net');
const { X509Certificate, createHash } = require('node:crypto');
const path = require('node:path');
const lab = path.resolve(process.env.CLUSTER_LAB || 'build/lab');
process.umask(0o077);
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const grid = process.argv[2] === 'grid';
const capture = process.argv[2] === 'capture';
const profile = fs.mkdtempSync(path.join(lab, 'profile-'));
const waiting = new Map();
let browser, sequence = 0, sessionId, incoming = '', decoder = {}, connected = false;

function rpc(method, params = {}, session = sessionId) {
  return new Promise((resolve, reject) => {
    const id = ++sequence;
    const timeout = setTimeout(() => { waiting.delete(id); reject(Error(method)); }, 20000);
    waiting.set(id, response => {
      clearTimeout(timeout);
      if (response.error) reject(Error(method));
      else resolve(response.result);
    });
    browser.stdio[3].write(JSON.stringify({ id, method, params, sessionId: session }) + '\0');
  });
}

function receive(data) {
  incoming += data;
  let end;
  while ((end = incoming.indexOf('\0')) >= 0) {
    const message = JSON.parse(incoming.slice(0, end));
    incoming = incoming.slice(end + 1);
    waiting.get(message.id)?.(message);
    waiting.delete(message.id);
    if (message.method === 'Media.playerPropertiesChanged') {
      for (const { name, value } of message.params.properties) {
        if (/^k(VideoDecoderName|IsPlatformVideoDecoder|VideoTracks|VideoDecoderConfig)$/.test(name)) {
          decoder[name] = value;
        }
      }
    }
  }
}

async function evaluate(expression) {
  const result = await rpc('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw Error('Page evaluation failed');
  return result.result.value;
}

async function screenshot(file) {
  const {data} = await rpc('Page.captureScreenshot', { format: 'png', fromSurface: true });
  fs.writeFileSync(file, Buffer.from(data, 'base64'));
}

function viewer() {
  return new Promise((resolve, reject) => {
    let buffer = '';
    net.connect(path.join(lab, 'viewer.sock'))
      .on('data', data => { buffer += data; })
      .on('end', () => resolve(new URL(buffer.trim())))
      .on('error', reject);
  });
}

async function main() {
  const url = grid ? new URL(process.argv[3] || 'http://localhost:5173/') : await viewer();
  const flags = ['--user-data-dir=' + profile, '--ozone-platform=wayland', '--kiosk', '--no-first-run',
    '--no-default-browser-check', '--remote-debugging-pipe'];
  // Pin just the public key of the server listening locally on the viewer port.
  if (url.protocol === 'https:') {
    const cert = spawnSync('openssl', ['s_client', '-connect', '127.0.0.1:' + (url.port || 443)], { input: '' });
    const key = new X509Certificate(cert.stdout).publicKey.export({ type: 'spki', format: 'der' });
    flags.push('--ignore-certificate-errors-spki-list=' + createHash('sha256').update(key).digest('base64'));
  }
  url.searchParams.set('clusterOnly', '1');
  if (grid) url.searchParams.set('grid', '1');
  const token = url.searchParams.get('token');
  url.searchParams.delete('token');
  browser = spawn('chromium', [...flags, 'about:blank'], { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });
  browser.stdio[4].setEncoding('utf8').on('data', receive);
  browser.on('exit', () => {
    fs.rmSync(profile, { recursive: true, force: true });
    if (connected) process.exit(0);
  });
  const gpu = await rpc('SystemInfo.getInfo');
  const {targetInfos} = await rpc('Target.getTargets');
  const targetId = targetInfos.find(t => t.type === 'page').targetId;
  sessionId = (await rpc('Target.attachToTarget', { targetId, flatten: true })).sessionId;
  await rpc('Page.enable');
  await rpc('Media.enable');
  await rpc('Page.navigate', { url: url.href });
  if (process.argv[4] === 'legacy') {
    await sleep(2200);
    const dimensions = await evaluate(`(() => {
      const c = document.querySelector('#cluster-screen');
      const report = [];
      for (const [w,h] of [[1920,720],[1080,1080]]) {
        c.width = w;
        c.height = h;
        const box = c.getBoundingClientRect();
        const style = getComputedStyle(c);
        report.push({ w,h, rect:box.toJSON(), fit:style.objectFit, ratio:style.aspectRatio,
          clip:style.clipPath, transform:style.transform, radius:style.borderRadius, dpr:devicePixelRatio });
      }
      return report;
    })()`);
    console.log(JSON.stringify(dimensions));
    return;
  }
  for (let i = 0; i < 80; i++) {
    await sleep(250);
    if (await evaluate('typeof clusterStats === "function"')) { connected = true; break; }
  }
  if (!connected) throw Error('Cluster page unavailable');
  if (process.argv[4] === 'reference') {
    const dir = path.resolve(process.argv[5]);
    const encoded = fs.readFileSync(path.join(dir, 'match.h264')).toString('base64');
    const config = fs.readFileSync(path.join(dir, '111.avcc'));
    const codec = 'avc1.' + config.subarray(1,4).toString('hex');
    const result = await evaluate(`(async () => {
      const input = Uint8Array.from(atob('${encoded}'), c=>c.charCodeAt(0));
      let decoded;
      const decoder = new VideoDecoder({output: f => { decoded = f; }, error: () => {}});
      decoder.configure({codec:'${codec}', hardwareAcceleration:'prefer-software'});
      decoder.decode(new EncodedVideoChunk({data: input, timestamp:0, type:'key'}));
      await decoder.flush();
      if (!decoded) throw Error('No reference output');
      const buffer = new Uint8Array(decoded.allocationSize());
      const planes = await decoded.copyTo(buffer);
      let bytes = '';
      for (let i=0; i<buffer.length; i+=8192) bytes += String.fromCharCode(...buffer.subarray(i,i+8192));
      const info = {color:decoded.colorSpace.toJSON(), format:decoded.format, planes, bytes:btoa(bytes)};
      decoded.close();
      decoder.close();
      return info;
    })()`);
    const {bytes,...details} = result;
    fs.writeFileSync(path.join(dir, 'reference.raw'), Buffer.from(bytes,'base64'));
    await sleep(400);
    console.log(JSON.stringify({details,decoder}));
    return;
  }
  if (token) {
    await evaluate("localStorage.setItem('playport-token'," + JSON.stringify(token) + ")");
    await rpc('Page.reload');
    await sleep(1500);
  }
  const hw = gpu.gpu;
  const features = { decode: hw.featureStatus.video_decode, gl: hw.auxAttributes.glRenderer,
    compositor: hw.featureStatus.gpu_compositing, canvas: hw.featureStatus['2d_canvas'] };
  for (let i = 0; ; i++) {
    const stats = await evaluate('window.clusterStats?.()');
    if (!stats) { await sleep(500); continue; }
    const report = { pid: browser.pid, ...stats, features, decoder };
    fs.writeFileSync(path.join(lab, 'chrome.tmp'), JSON.stringify(report));
    fs.renameSync(path.join(lab, 'chrome.tmp'), path.join(lab, 'chrome.json'));
    if (grid) {
      await screenshot(path.join(lab, 'grid.png'));
      console.log(JSON.stringify(report));
      for (const [width, height] of [[1080,1080],[720,1280],[1280,720]]) {
        await rpc('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor:1, mobile:false});
        await sleep(450);
        const box = await evaluate('clusterStats().rect');
        if (box.width !== Math.min(width, height) || box.width !== box.height ||
            box.x*2 + box.width !== width || box.y*2 + box.height !== height) throw Error('Geometry');
        console.log(width, height, box.width, box.height, box.x, box.y);
      }
      return;
    }
    if (capture && stats.decoded > 0) {
      await evaluate('capture111()');
      for (let attempt = 0; attempt < 80; attempt++) {
        await sleep(250);
        const frame = await evaluate('read111()');
        if (!frame) continue;
        const out = fs.mkdtempSync(path.join(lab, 'web-'));
        const {png, data, ...description} = frame;
        fs.writeFileSync(path.join(out, 'webcodecs.raw'), Buffer.from(data, 'base64'));
        fs.writeFileSync(path.join(out, 'canvas.png'), Buffer.from(png.split(',')[1], 'base64'));
        fs.writeFileSync(path.join(out, 'frame.json'), JSON.stringify(description, null, 2));
        await screenshot(path.join(out, 'chromium.png'));
        console.log(out);
        return;
      }
      throw Error('No matching IDR');
    }
    if (i > 45 && !stats.decoded) throw Error('No video output');
    if (fs.existsSync(path.join(lab, 'chrome.stop'))) {
      fs.unlinkSync(path.join(lab, 'chrome.stop'));
      return;
    }
    await sleep(500);
  }
}

async function stop() {
  if (browser && browser.exitCode === null) await rpc('Browser.close', {}, null).catch(() => browser.kill());
}
process.once('SIGINT', stop);
process.once('SIGTERM', stop);
main().catch(e => {
  console.error('Chromium test failed:', /^[A-Za-z0-9 .]+$/.test(e.message) ? e.message : e.name);
  process.exitCode = 1;
}).finally(stop);
