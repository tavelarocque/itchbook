// Write down Bitstamp's public order stream, every order by its number. It only listens: no account, no key, no order.
//
//   node m16/record.mjs --out DIR --until 2027-01-02T08:00:00Z PAIR...      e.g. usdtusd usdcusd
//   node m16/record.mjs --count 60 PAIR...                                 only counts messages and keeps nothing
//
// DIR/PAIR/2026-12-30T05-01.jsonl.gz holds one hour (UTC), one JSON a line. A new start within the hour makes -02:
//   {"at": ms, "m": {...}}       a message as it came, and when
//   {"at": ms, "book": {...}}    the whole book, asked for over HTTP every ten minutes, to check the stream with
//   {"at": ms, "gap": "why"}     the connection was lost here. What follows begins with a new book
import fs from "fs";
import path from "path";
import zlib from "zlib";

const args = process.argv.slice(2), option = (name) => { const i = args.indexOf(name); return i < 0 ? undefined : args.splice(i, 2)[1]; };
const out = option("--out"), until = Date.parse(option("--until") ?? ""), count = +(option("--count") ?? 0), pairs = args;
if (!pairs.length || (!count && !(out && until > Date.now()))) {
  console.error("usage: record.mjs --out DIR --until TIME PAIR...  or  record.mjs --count SECONDS PAIR...");
  process.exit(1);
}
const end = count ? Date.now() + count * 1000 : until;
const SILENCE = 30_000, BOOKS = +(process.env.BOOKS ?? 600_000), FIRST_BOOK = 5_000; // the first book only when the stream has been running
const files = {}, seen = Object.fromEntries(pairs.map((p) => [p, 0]));
let ws, last = 0, tries = 0, books, done = false;

const say = (...x) => console.log(new Date().toISOString().slice(0, 19), ...x);
function write(pair, row) {
  if (count) return;
  const hour = new Date(row.at).toISOString().slice(0, 13);
  if (files[pair]?.hour !== hour) {
    files[pair]?.gz.end();
    const dir = path.join(out, pair);
    fs.mkdirSync(dir, { recursive: true });
    // Never add to an old file: if the machine went down while writing, its end is broken and would hide what follows.
    let k = 1, file;
    do file = path.join(dir, `${hour}-${String(k++).padStart(2, "0")}.jsonl.gz`); while (fs.existsSync(file));
    const gz = zlib.createGzip({ level: 6 });
    gz.pipe(fs.createWriteStream(file));
    files[pair] = { hour, gz };
  }
  files[pair].gz.write(JSON.stringify(row) + "\n");
}
async function book(pair) {
  try {
    const r = await fetch(`https://www.bitstamp.net/api/v2/order_book/${pair}/?group=2`, { signal: AbortSignal.timeout(20_000) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    write(pair, { at: Date.now(), book: await r.json() });
  } catch (e) {
    say(pair, "no book:", e.message);
  }
}
async function allBooks() {
  for (const p of pairs) { await book(p); await new Promise((go) => setTimeout(go, 300)); }
}
function connect() {
  ws = new WebSocket("wss://ws.bitstamp.net");
  const mine = ws;
  last = Date.now();
  ws.onopen = () => {
    say("connected");
    for (const p of pairs) for (const c of ["live_orders", "live_trades"]) mine.send(JSON.stringify({ event: "bts:subscribe", data: { channel: `${c}_${p}` } }));
    clearInterval(books);
    if (!count) { setTimeout(allBooks, FIRST_BOOK); books = setInterval(allBooks, BOOKS); }
  };
  ws.onmessage = ({ data }) => {
    const at = Date.now(), m = JSON.parse(data);
    last = at;
    tries = 0;
    if (m.event === "bts:request_reconnect") return lost("asked to reconnect");
    if (m.event.startsWith("bts:")) { if (m.event === "bts:error") say(data); return; }
    const pair = m.channel.slice(m.channel.lastIndexOf("_") + 1);
    seen[pair]++;
    write(pair, { at, m });
  };
  ws.onclose = (e) => mine === ws && lost(`closed ${e.code}`);
  ws.onerror = () => {}; // a close follows
}
function lost(why) {
  if (done) return;
  say("lost:", why);
  const at = Date.now();
  for (const p of pairs) write(p, { at, gap: why });
  clearInterval(books);
  const old = ws;
  ws = null;
  old?.close();
  setTimeout(connect, Math.min(1000 * 2 ** tries++, 60_000));
}
setInterval(() => {
  const now = Date.now();
  if (ws && now - last > SILENCE) lost("silence");
  if (now >= end) finish("the time is up");
}, 1000);
setInterval(() => Object.values(files).forEach(({ gz }) => gz.flush()), 60_000); // a crash costs a minute at most
if (!count) setInterval(() => say(pairs.map((p) => `${p} ${seen[p]}`).join(", ")), 600_000);
async function finish(why) {
  if (done) return;
  done = true;
  clearInterval(books);
  if (!count) { await allBooks(); await new Promise((go) => setTimeout(go, 3000)); }
  ws?.close();
  say(why, JSON.stringify(seen));
  await Promise.all(Object.values(files).map(({ gz }) => new Promise((go) => gz.end(go))));
  setTimeout(() => process.exit(0), 500);
}
process.on("SIGINT", () => finish("stopped"));
process.on("SIGTERM", () => finish("stopped"));
connect();
