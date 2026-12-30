// Regenerate the two native icons from the dashboard logo with the browser test tools.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

async function main() {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_BINARY || undefined});
  try {
    const page = await browser.newPage();
    const html = fs.readFileSync(path.join(__dirname,"../llm_dev/assets/index.html"),"utf8");
    const mark = html.match(/<svg viewBox="0 0 36 36"[^]*?<\/svg>/)[0];
    await page.setContent('<style>body {margin:0} svg {width:100%;height:auto}</style>' + mark);
    const pngs = new Map();
    for (const size of [16,32,48,64,128,256,512,1024]) {
      await page.setViewportSize({width:size,height:size});
      pngs.set(size, await page.screenshot({omitBackground:true}));
    }
    const sizes = [16,32,48,64,128,256];
    const header = Buffer.alloc(6+16*sizes.length);
    header.writeUInt16LE(1,2);
    header.writeUInt16LE(sizes.length,4);
    let offset = header.length;
    const images = sizes.map((size,i) => {
      const image = pngs.get(size);
      const entry = 6+16*i;
      header[entry] = header[entry+1] = size % 256;
      header.writeUInt16LE(1,entry+4);
      header.writeUInt16LE(32,entry+6);
      header.writeUInt32LE(image.length,entry+8);
      header.writeUInt32LE(offset,entry+12);
      offset += image.length;
      return image;
    });
    fs.writeFileSync(path.join(__dirname,"llm-dev.ico"),Buffer.concat([header,...images]));
    function element(tag,bytes) {
      const prefix = Buffer.alloc(8);
      prefix.write(tag);
      prefix.writeUInt32BE(8+bytes.length,4);
      return Buffer.concat([prefix,bytes]);
    }
    const icons = {icp4:16,icp5:32,icp6:64,ic07:128,ic08:256,ic09:512,ic10:1024};
    const entries = Object.entries(icons).map(([tag,size]) => element(tag,pngs.get(size)));
    fs.writeFileSync(path.join(__dirname,"llm-dev.icns"),element("icns",Buffer.concat(entries)));
  } finally {
    await browser.close();
  }
}
main().catch(err => { console.error(err); process.exitCode = 1; });
