'use client';
import { useState } from 'react';
import { postJson } from '@/lib/api';
import { btnPrimary, btnGhost, fieldCls } from '../ui';

type Block = { version:string; original:string; count:number; undo:boolean; candidate?:string };

export function RevisionPanel({code, files, runner, busy, refresh}: {
  code:string; files:string[]; runner:string; busy:boolean; refresh:()=>void
}) {
  const [file,setFile]=useState('');
  const [index,setIndex]=useState(0);
  const [block,setBlock]=useState<Block>();
  const [task,setTask]=useState('');
  const [candidate,setCandidate]=useState('');
  const [pending,setPending]=useState(false);
  const [status,setStatus]=useState('');
  if (!files.length) return null;
  async function request(action:string, i=index, selected=file) {
    setPending(true); setStatus('');
    try {
      const payload={action,code,file:selected,index:i,task,runner,candidate,version:block?.version};
      const result=await postJson<Block>('/api/revision', payload);
      if (action==='apply'||action==='undo') {
        setBlock(undefined); setFile(''); setTask(''); refresh();
        setStatus('Source saved. Recompile in Library and check related notes, questions and videos before sharing.');
      } else {
        setFile(selected); setIndex(i); setBlock(result); setCandidate(result.candidate??result.original);
      }
    } catch(e) { setStatus(e instanceof Error?e.message:'Could not load source'); }
    finally {setPending(false);}
  }
  return <details className="mt-4 rounded-xl border border-slate-400/30 p-4 text-sm">
    <summary className="cursor-pointer font-semibold">Correct a slide or passage</summary>
    <fieldset disabled={pending||busy} className="mt-3 min-w-0 space-y-3">
      <label className="block">Source file<select value={file} className={fieldCls} onChange={e=>void request('read',0,e.target.value)}>
        <option disabled value="">Choose a source</option>{files.map(f=><option key={f}>{f}</option>)}
      </select></label>
      {block && <>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={btnGhost} disabled={!index} onClick={()=>void request('read',index-1)}>Previous</button>
          <span>Block {index+1} of {block.count}</span>
          <button type="button" className={btnGhost} disabled={index+1>=block.count} onClick={()=>void request('read',index+1)}>Next</button>
          {block.undo && <button type="button" className={btnGhost} onClick={()=>void request('undo')}>Undo last file edit</button>}
        </div>
        <div className="grid min-w-0 gap-3 xl:grid-cols-2">
          <label className="min-w-0">Original<textarea className={fieldCls+' font-mono text-xs'} rows={9} readOnly value={block.original}/></label>
          <label className="min-w-0">Proposed source<textarea className={fieldCls+' font-mono text-xs'} rows={9} value={candidate} onChange={e=>setCandidate(e.target.value)}/></label>
        </div>
        <label className="block">Optional AI correction<input className={fieldCls} value={task} placeholder="Simplify the explanation and keep the equation" onChange={e=>setTask(e.target.value)}/></label>
        <p className="text-xs">Suggest sends this original block and your instruction to your selected runner. Applying changes only this source block. Related files stay unchanged.</p>
        <div className="flex flex-wrap gap-2">
          <button className={btnGhost} type="button" disabled={!task.trim()} onClick={()=>void request('suggest')}>Suggest revision</button>
          <button className={btnGhost} type="button" onClick={()=>setCandidate(block.original)}>Discard suggestion</button>
          <button className={btnPrimary} type="button" disabled={!candidate.trim()||candidate===block.original} onClick={()=>void request('apply')}>Apply this block</button>
        </div>
      </>}
    </fieldset>
    <p role="status" className="mt-2">{pending?'Working…':status}</p>
  </details>;
}
