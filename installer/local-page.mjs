// The page of the whiteboard and its fonts, answered here so that opening the board asks no other computer for anything: by itself the page loads
// its fonts from esm.sh. local-only.mjs loads this; its rule for the page blocks what is missing here, and the browser takes a font of the system.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';

const dist = path.dirname(process.argv[1] ?? '');
// what the package brings, for each family the page can ask for; the same stand-ins as in the pictures the program makes itself
const FONTS = { Excalifont: 'Excalifont', Virgil: 'Virgil', Cascadia: 'CascadiaCode', ComicShanns: 'CascadiaCode',
  Liberation: 'LiberationSans', Nunito: 'LiberationSans', Lilita: 'LiberationSans' };
const packed = new Map();

/** A TTF as WOFF2, the only form that the page's export to SVG reads: every table as it is, all of them under one Brotli stream. */
export function woff2(ttf) {
  const rows = [], tables = [];
  let whole = 12;
  for (let at = 12; at < 12 + 16 * ttf.readUInt16BE(4); at += 16) {
    const tag = ttf.toString('latin1', at, at + 4), start = ttf.readUInt32BE(at + 8), size = ttf.readUInt32BE(at + 12), digits = [];
    for (let n = size, more = 0; n || !more; n >>>= 7, more = 128) digits.unshift((n & 127) | more); // seven bits each, all but the last marked
    rows.push(Buffer.from([/glyf|loca/.test(tag) ? 0xff : 0x3f]), ttf.subarray(at, at + 4), Buffer.from(digits)); // "not transformed", per table
    tables.push(ttf.subarray(start, start + size));
    whole += 16 + Math.ceil(size / 4) * 4;
  }
  const stream = zlib.brotliCompressSync(Buffer.concat(tables), { params: { [zlib.constants.BROTLI_PARAM_QUALITY]: 5 } });
  const body = Buffer.concat([Buffer.alloc(48), ...rows, stream]), head = Buffer.alloc(Math.ceil(body.length / 4) * 4);
  body.copy(head);
  head.write('wOF2', 'latin1');
  ttf.copy(head, 4, 0, 4);
  head.writeUInt32BE(head.length, 8);
  head.writeUInt16BE(tables.length, 12);
  head.writeUInt32BE(whole, 16);
  head.writeUInt32BE(stream.length, 20);
  return head;
}

/** Answers the page and its fonts; false for everything else, and when a file is not there: then the program answers. */
export function served({ method, url }, res) {
  const font = FONTS[/^\/fonts\/(\w+)\//.exec(url)?.[1]];
  if (method !== 'GET' || !(font || /^\/(index\.html)?(\?|$)/.test(url))) return false;
  try {
    if (font && !packed.has(font)) packed.set(font, woff2(fs.readFileSync(path.join(dist, `../assets/fonts/${font}-Regular.ttf`))));
    const page = font ? '' : fs.readFileSync(path.join(dist, 'frontend/index.html'), 'utf8');
    res.setHeader('Content-Type', font ? 'font/woff2' : 'text/html; charset=utf-8');
    res.end(packed.get(font) ?? page.replace('<head>', '<head><script>window.EXCALIDRAW_ASSET_PATH = "/"</script>'));
  } catch { return false; }
  return true;
}
