// Run with playwright-core, mediabunny and a local Chrome installation.
const {chromium} = require('playwright-core');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
(async () => {
  const dir = process.argv[2];
  const bundle = path.join(path.dirname(require.resolve('mediabunny')), 'mediabunny.mjs');
  fs.copyFileSync(bundle, path.join(dir,'media.mjs'));
  fs.writeFileSync(path.join(dir,'stage.html'), '<canvas width="1280" height="720"></canvas>');
  const browser = await chromium.launch({channel:'chrome', args:['--allow-file-access-from-files']});
  try {
    const page = await browser.newPage();
    await page.goto(pathToFileURL(path.join(dir, 'stage.html')).href);
    const result = await page.evaluate(async frames => {
      const {CanvasSource,Output,Mp4OutputFormat,BufferTarget} = await import('./media.mjs');
      const canvas = document.querySelector('canvas');
      const ctx = canvas.getContext('2d', {alpha:false});
      const source = new CanvasSource(canvas, {codec:'avc',bitrate:6000000});
      const output = new Output({format:new Mp4OutputFormat(),target:new BufferTarget()});
      output.addVideoTrack(source,{frameRate:30});
      await output.start();
      let current=-1, img;
      for (let i=0;i<frames.length;i++){
        const [plate,pos] = frames[i];
        if (plate!==current) {
          current=plate;
          img=new Image();img.src=plate+'.png';await img.decode();
        }
        ctx.drawImage(img,0,0);
        if(pos) for (const [r,c] of [[14,'#163453'],[10,'#69e5cd'],[5,'#ffffff']]){
          ctx.fillStyle=c; ctx.beginPath();ctx.arc(...pos,r,0,2*Math.PI);ctx.fill();
        }
        await source.add(i/30,1/30);
      }
      await output.finalize();
      return await new Promise(resolve=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result.split(',')[1]);
        reader.readAsDataURL(new Blob([output.target.buffer]));
      });
    },JSON.parse(fs.readFileSync(path.join(dir,'frames.json'))));
    fs.writeFileSync(path.join(dir,'browser.mp4'),Buffer.from(result,'base64'));
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
