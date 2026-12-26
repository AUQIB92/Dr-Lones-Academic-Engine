import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {revision} from '../server/revisions.js';
import {JobLock} from '../server/jobs.js';
import {buildPrompt} from '../server/runners/prompts.js';

test('review only changes the selected frame, rejects stale changes and restores the original',async t=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'ae-test-'));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
  fs.mkdirSync(path.join(root,'Slides','CS502'),{recursive:true});
  const file='Slides/CS502/08-fcfs.tex', src=path.join(root,file);
  const original=String.raw`\begin{frame}Arrival 1\end{frame}
\begin{frame}Duration 4\end{frame}`;
  fs.writeFileSync(src,original);
  const lock=new JobLock();
  const opts={file,code:'CS502',index:0};
  const request=(action,extra={})=>revision(root,{...opts,action,...extra},lock,(_,dir)=>({
    async runWorkflow(spec,send){
      assert.match(spec.prompt,/context = hospital queue/);
      assert.match(spec.prompt,/plain language at every difficulty level/);
      const old=fs.readFileSync(path.join(dir,'original.txt'),'utf8');
      fs.writeFileSync(path.join(dir,'candidate.txt'),old.replace('Arrival 1','Arrival 3'));
      send({type:'done',code:0});
    }
  }));
  const {version}=await request('read');
  const {candidate}=await request('suggest',{version,task:'Update arrival',teachingBrief:JSON.stringify({context:'hospital queue'})});
  assert.equal(fs.readFileSync(src,'utf8'),original);
  lock.tryAcquire('CS502','test');
  await assert.rejects(request('apply',{version,candidate}),/active/);
  lock.release('CS502','test');
  await request('apply',{version,candidate});
  assert.equal(fs.readFileSync(src,'utf8'),original.replace('Arrival 1','Arrival 3'));
  await assert.rejects(request('apply',{version,candidate}),/changed/);
  await request('undo',{version:(await request('read')).version});
  assert.equal(fs.readFileSync(src,'utf8'),original);
  await assert.rejects(request('read',{file:'Slides/CS502/../other.tex'}));
});
test('calibration and renderer reach the prompt',()=>{
  const prompt=buildPrompt('explainer-video',{courseCode:'CS502',options:{teachingBrief:'New learners',renderer:'Diagram'}});
  assert.match(prompt,/New learners/);
  assert.match(prompt,/Use Manim exclusively/);
  assert.doesNotMatch(prompt,/diagram <slug>/);
});

test('video overrides are distinct from written material preferences',()=>{
  const teachingBrief=JSON.stringify({language:'French',minutes:'50',length:'Concise',context:'hospital queue',rigor:'Advanced'});
  const options={teachingBrief,narration:'hi-en',presentation:'Numerical worked example',pacing:'Brisk recap',duration:'5 min'};
  const ctx={courseCode:'CS502',lecture:'08',options};
  const video=buildPrompt('explainer-video',ctx);
  for(const value of ['Hindi + English','Numerical worked example','Brisk recap','5 min','hospital queue','boundary case']) assert.ok(video.includes(value),value);
  assert.doesNotMatch(video,/French|minutes = 50|Concise/);
  for(const workflow of ['lecture-plan','create-lecture','lecture-notes','create-assignment','lab-manual','coding-assignment','competitive-exam-questions']){
    const prompt=buildPrompt(workflow,ctx);
    for(const value of ['French','Concise','minutes = 50','hospital queue','boundary case']) assert.ok(prompt.includes(value),workflow+' '+value);
    assert.doesNotMatch(prompt,/Hindi \+ English|Brisk recap/);
  }
});

test('slide clarity applies by default and survives advanced multilingual preferences',()=>{
  for (const workflow of ['lecture-plan','create-lecture','build-week','quality-autofix']) {
    for (const teachingBrief of ['',JSON.stringify({rigor:'Advanced',language:'Hindi'})]) {
      const prompt = buildPrompt(workflow,{courseCode:'CS502',lecture:'08',options:{teachingBrief}});
      assert.match(prompt,/plain language at every difficulty level/);
      assert.match(prompt,/smallest concrete example/);
      assert.doesNotMatch(prompt,/--no-burn/);
      if (teachingBrief) assert.match(prompt,/language = Hindi/);
    }
  }
});
