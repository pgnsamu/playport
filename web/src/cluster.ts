import { VideoPlayer } from './video';
import { Connection } from './ws';
import { resolveToken } from './token';
import { VideoCodec, type VideoConfigMessage, type WireMessage } from './protocol';

const params = new URLSearchParams(location.search);
const grid = params.get('grid') === '1';
const diagnostic = grid || params.get('diag') === '1';
document.body.replaceChildren();
document.body.id = 'cluster-only';
const surface = document.createElement('div');
const canvas = document.createElement('canvas');
const info = document.createElement('output');
canvas.width = canvas.height = 1080;
surface.append(canvas);
document.body.append(surface, info);
const metrics = {
  received: 0, bytes: 0, decoded: 0, drawn: 0, raf: 0, errors: 0, disconnects: 0,
  decodeMs: 0, drawMs: 0, maxQueue: 0, requested: '', coded: '', visible: '', display: '', format: '',
};
let latest = 0;
let digest: Promise<string> | undefined;
let pending = false;
let status = '';
let config: VideoConfigMessage | undefined;
let capture = false;
let frozen = false;
let snapshot: Promise<unknown> | undefined;
const player = new VideoPlayer(canvas, error => {
  status = error;
  if (error) metrics.errors++;
  describe();
}, painted, () => connection.send({ type: 'keyframe', streamType: 111 }));

function geometry() {
  const box = canvas.getBoundingClientRect();
  const css = getComputedStyle(canvas);
  return {
    bitmap: [canvas.width, canvas.height], rect: box.toJSON(), css: [css.width, css.height],
    viewport: [innerWidth, innerHeight], screen: [screen.width, screen.height], dpr: devicePixelRatio,
    zoom: visualViewport?.scale, transform: css.transform, fit: css.objectFit, aspect: css.aspectRatio,
    queue: player.decodeQueueSize, visibility: document.visibilityState,
  };
}

function describe() {
  if (!diagnostic && !status) { info.hidden = true; return; }
  info.hidden = false;
  const g = geometry();
  info.textContent = [
    status, `Canvas ${g.bitmap.join(' × ')} · CSS ${g.css.join(' × ')}`,
    `Viewport ${g.viewport.join(' × ')} · DPR ${g.dpr} · zoom ${g.zoom}`,
    `111 · ${metrics.requested} → ${metrics.coded} → ${metrics.display}`,
  ].filter(Boolean).join('\n');
}

function pattern() {
  const size = Math.round(Math.min(innerWidth, innerHeight) * devicePixelRatio);
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  const half = size / 2;
  ctx.fillStyle = '#101923';
  ctx.fillRect(0, 0, size, size);
  ctx.strokeStyle = '#51687a';
  ctx.beginPath();
  for (let i = 1; i < 20; i++) {
    const p = Math.floor(size * i / 20) + .5;
    ctx.moveTo(p, 0); ctx.lineTo(p, size);
    ctx.moveTo(0, p); ctx.lineTo(size, p);
  }
  ctx.stroke();
  ctx.strokeStyle = '#55e9db';
  ctx.lineWidth = 2;
  for (const fraction of [.25, .5, .7, .99]) {
    ctx.beginPath();
    ctx.arc(half, half, half * fraction, 0, Math.PI * 2);
    ctx.stroke();
    ctx.strokeRect(half * (1 - fraction), half * (1 - fraction), size * fraction, size * fraction);
  }
  ctx.strokeStyle = 'white';
  ctx.beginPath();
  ctx.moveTo(0, 0); ctx.lineTo(size, size);
  ctx.moveTo(size, 0); ctx.lineTo(0, size);
  ctx.stroke();
  const n = Math.floor(size / 9);
  for (let i = 0; i < 3; i++) {
    const x = Math.floor(half - n * 1.6 + i * n * 1.1);
    const y = Math.floor(size * .58);
    const pixels = ctx.createImageData(n, n);
    for (let j = 0; j < n * n; j++) {
      const col = j % n, row = Math.floor(j / n);
      const c = ((i === 0 ? col : i === 1 ? row : col + row) % 2) * 255;
      pixels.data.set([c, c, c, 255], j * 4);
    }
    ctx.putImageData(pixels, x, y);
  }
}

function painted(frame: VideoFrame, drawStart: number) {
  metrics.decoded++;
  metrics.decodeMs += drawStart - frame.timestamp / 1000;
  metrics.drawMs += performance.now() - drawStart;
  metrics.visible = `${frame.visibleRect?.width}x${frame.visibleRect?.height}`;
  metrics.coded = `${frame.codedWidth}x${frame.codedHeight}`;
  metrics.format = frame.format ?? 'opaque';
  metrics.drawn++;
  metrics.display = `${frame.displayWidth}x${frame.displayHeight}`;
  if (!pending) {
    pending = true;
    requestAnimationFrame(() => { pending = false; metrics.raf++; });
  }
  if (capture && frame.timestamp === latest) {
    frozen = true;
    capture = false;
    const clone = frame.clone();
    const png = canvas.toDataURL('image/png');
    snapshot = Promise.all([copyFrame(clone), digest]).then(([raw, sha256]) => ({
      ...raw, sha256, png, geometry: geometry(), metrics,
    }));
  }
}

async function copyFrame(frame: VideoFrame) {
  try {
    const data = new Uint8Array(frame.allocationSize());
    const planes = await frame.copyTo(data);
    let bytes = '';
    for (let i = 0; i < data.length; i += 8192) bytes += String.fromCharCode(...data.subarray(i, i + 8192));
    return { data: btoa(bytes), planes, format: frame.format, color: frame.colorSpace.toJSON(), rect: frame.visibleRect?.toJSON() };
  } finally { frame.close(); }
}

function handle(message: WireMessage) {
  if (message.streamType !== 111 || frozen) return;
  if (message.kind === 'video-config') {
    metrics.requested = `${message.width}x${message.height}`;
    if (config?.codec === message.codec && player.isConfigured &&
        config.codecData.length === message.codecData.length &&
        config.codecData.every((byte, i) => byte === message.codecData[i])) return;
    config = message;
    player.configure(message);
  } else if (message.kind === 'video-frame') {
    metrics.received++;
    metrics.bytes += message.data.length;
    let tag: number | undefined;
    if (capture && latest === 0 && message.keyframe && config?.codec === VideoCodec.H264) {
      // Start a clean decoder at the captured IDR. Match by timestamp even with delayed output.
      player.configure(config);
      tag = latest = Math.max(1, Math.round(performance.now() * 1000));
      digest = crypto.subtle.digest('SHA-256', new Uint8Array(message.data)).then(hash =>
        Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join(''));
    }
    player.pushFrame(message, tag);
    metrics.maxQueue = Math.max(metrics.maxQueue, player.decodeQueueSize);
  } else if (message.kind === 'screen-active' && !message.active) {
    player.close();
    config = undefined;
    canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height);
  }
}

const token = resolveToken();
const connection = new Connection(token, {
  onWire: handle,
  onServer: () => {},
  onState: state => {
    if (state === 'closed') { metrics.disconnects++; player.close(); config = undefined; }
  },
}, true);

Object.assign(window, {
  clusterStats: () => ({ ...metrics, ...geometry() }),
  capture111: () => {
    if (config?.codec !== VideoCodec.H264) throw Error('Waiting for H.264 configuration');
    latest = 0;
    capture = true;
    snapshot = undefined;
    connection.send({ type: 'keyframe', streamType: 111 });
  },
  read111: () => snapshot,
  resume111: () => { frozen = capture = false; connection.send({ type: 'keyframe', streamType: 111 }); },
});

function resize() {
  if (grid) pattern();
  describe();
}
window.addEventListener('resize', resize);
resize();
if (!grid && token) connection.connect();
if (!grid && !token) { status = 'Apri prima il link personale PlayPort in questo profilo.'; describe(); }
if (diagnostic) window.setInterval(describe, 1000);
