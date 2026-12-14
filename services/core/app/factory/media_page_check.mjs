import fs from 'node:fs/promises';
import {createReadStream, existsSync} from 'node:fs';
import http from 'node:http';
import crypto from 'node:crypto';
import path from 'node:path';

if(process.platform!=='linux')throw new Error('Linux runtime required');

async function loadPuppeteer(){
 const candidates=[
  process.env.PUPPETEER_MODULE,
  'puppeteer-core',
  'puppeteer',
  '/srv/video-factory/projects/stage4-revision3/node_modules/puppeteer-core/lib/esm/puppeteer/puppeteer-core.js',
 ].filter(Boolean);
 for(const mod of candidates){
  try{const m=await import(mod);return m.default||m;}catch{}
 }
 throw new Error('puppeteer-core not found; install puppeteer-core or set PUPPETEER_MODULE');
}

function findChrome(){
 const candidates=[
  process.env.CHROME_EXECUTABLE_PATH,
  process.env.PUPPETEER_EXECUTABLE_PATH,
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
  '/usr/bin/google-chrome',
  '/usr/bin/google-chrome-stable',
 ].filter(Boolean);
 for(const p of candidates){if(existsSync(p))return p;}
 return undefined;
}

const puppeteer=await loadPuppeteer();
const root=process.argv[2], expected=process.argv[3];
const server=http.createServer(async(req,res)=>{
 try{
  const name=new URL(req.url,'http://localhost').pathname.slice(1)||'index.html';
  if(!['index.html','final.mp4'].includes(name)){res.writeHead(404);res.end();return}
  const file=path.join(root,name),stat=await fs.stat(file);let start=0,end=stat.size-1;
  if(req.headers.range){const m=/^bytes=(\d+)-(\d*)$/.exec(req.headers.range);if(!m){res.writeHead(416);res.end();return}start=Number(m[1]);if(m[2])end=Math.min(end,Number(m[2]));if(start>end){res.writeHead(416);res.end();return}}
  const headers={'Content-Type':name.endsWith('.mp4')?'video/mp4':'text/html; charset=utf-8','Content-Length':end-start+1,'Accept-Ranges':'bytes'};
  if(req.headers.range)headers['Content-Range']=`bytes ${start}-${end}/${stat.size}`;
  res.writeHead(req.headers.range?206:200,headers);const stream=createReadStream(file,{start,end});res.on('close',()=>stream.destroy());stream.pipe(res);
 }catch{if(!res.headersSent)res.writeHead(500);res.end()}
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const url=`http://127.0.0.1:${server.address().port}/`, result={server_only:true,screenshots_created:false,human_listening:false,viewports:[]};let browser;
try{
 const executablePath=findChrome();
 browser=await puppeteer.launch({...(executablePath?{executablePath}:{}),headless:true,args:['--no-sandbox','--disable-dev-shm-usage','--autoplay-policy=no-user-gesture-required']});
 const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(String(e)));
 for(const [width,height]of[[1280,900],[390,844]]){
  await page.setViewport({width,height});await page.goto(url,{waitUntil:'networkidle0'});
  await page.waitForFunction(()=>document.querySelector('video').readyState>=1);
  const meta=await page.evaluate(()=>{const v=document.querySelector('video');return {overflow:document.documentElement.scrollWidth>innerWidth,width:v.videoWidth,height:v.videoHeight,duration:v.duration,controls:v.controls}});
  if(meta.overflow||meta.width!==1080||meta.height!==1920||!meta.controls)throw new Error('Player layout/metadata failed');result.viewports.push(meta);
 }
 result.playback=await page.evaluate(async()=>{
  const v=document.querySelector('video');v.currentTime=0;v.playbackRate=1;
  return await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(new Error('Playback timeout')),(v.duration+20)*1000);v.addEventListener('ended',()=>{clearTimeout(timer);const q=v.getVideoPlaybackQuality();resolve({ended:v.ended,time:v.currentTime,rate:v.playbackRate,total_frames:q.totalVideoFrames,dropped_frames:q.droppedVideoFrames})},{once:true});v.addEventListener('error',()=>reject(new Error('Media error')),{once:true});v.play().catch(reject)});
 });
 const media=await fetch(url+'final.mp4');result.served_sha256=crypto.createHash('sha256').update(Buffer.from(await media.arrayBuffer())).digest('hex');
 const range=await fetch(url+'final.mp4',{headers:{Range:'bytes=0-1023'}});result.range_status=range.status;result.range_bytes=(await range.arrayBuffer()).byteLength;
 result.ok=result.served_sha256===expected&&result.playback.ended&&result.playback.rate===1&&result.range_status===206&&result.range_bytes===1024&&errors.length===0;
}catch(e){result.ok=false;result.error=String(e)}finally{if(browser)await browser.close();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));await fs.writeFile(path.join(root,'page-check.json'),JSON.stringify(result,null,2))}
if(!result.ok)process.exitCode=1;
