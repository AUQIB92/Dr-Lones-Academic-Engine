const {chromium}=require('playwright');
const out=__dirname+'/work/';
const url='https://auqib92.github.io/Dr-Lones-Academic-Engine/index.html#calendar?d=2026-06-22';
(async()=>{
const b=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
try{
const p=await b.newPage({viewport:{width:1440,height:900},deviceScaleFactor:1.5});
const snap=async(name)=>{await p.waitForTimeout(1550);await p.screenshot({path:out+name+'.jpg',quality:97});console.log(name,p.url(),(await p.locator('body').innerText()).slice(0,125))};
const section=async id=>p.locator(id).first().evaluate(e=>window.scrollTo({top:scrollY+e.getBoundingClientRect().top-75,behavior:'instant'}));
await p.goto(url,{waitUntil:'load',timeout:40000});await p.waitForTimeout(1800);
await section('#calendar');await snap('calendar');
await p.evaluate(()=>scrollTo({top:0,behavior:'instant'}));await snap('home');
await section('#courses');await snap('courses');
const link=await p.locator('a[href*="courses/cs502"]').first().getAttribute('href',{timeout:3500});
await p.goto(new URL(link,url).href,{waitUntil:'load'});await snap('os');
await p.locator('a[href*="05-process-concept-pcb.pdf"]').first().evaluate(e=>window.scrollTo({top:scrollY+e.getBoundingClientRect().top-395,behavior:'instant'}),null,{timeout:3500});
await snap('lecture');
}finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
