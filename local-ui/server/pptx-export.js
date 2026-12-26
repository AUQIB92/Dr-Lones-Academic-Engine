import os from 'node:os';
import path from 'node:path';
import {runTool,local} from './review.js';
import fs from 'node:fs/promises';
import { lectureArtifacts } from './courses.js';
import { HttpError, resolveWithin } from './security.js';
import { buildZip } from './student-zip.js';
import { texToText } from './moodle-quiz.js';

/**
 * Per-lecture PPTX export from Beamer sources: each frame becomes a slide
 * (title + bullets extracted from itemize/enumerate/plain paragraphs).
 * TikZ pictures and \includegraphics become explicit placeholder bullets
 * pointing at the PDF (diagrams are not redrawn in v1). Hand-written
 * minimal OOXML package (16:9, blank layout), no new dependency.
 */

function xmlEsc(s) {
  return String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&apos;');
}

export function parseFrames(tex) {
  const clean = String(tex)
    .replace(/(^|[^\\])%.*$/gm, '$1')
    .replace(/\\bibliography\{[^}]*\}/g, ' ')
    .replace(/\\bibliographystyle\{[^}]*\}/g, ' ')
    .replace(/\\renewcommand\{\\arraystretch\}\{[^}]*\}/g, ' ')
    .replace(/\\begin\{document\}[\s\S]*?(?=\\begin\{frame\})/, '');
  const frames = [];
  const re = /\\begin\{frame\}(?:\[[^\]]*\])?\s*(?:\{([^{}]*)\})?([\s\S]*?)\\end\{frame\}/g;
  let m;
  let skippedBlocks = 0;
  while ((m = re.exec(clean)) !== null) {
    let title = m[1] ? texToText(m[1]) : '';
    let body = m[2] || '';
    const ft = body.match(/\\frametitle\{([^{}]*)\}/);
    if (ft) title = texToText(ft[1]);
    body = body.replace(/\\frametitle\{[^{}]*\}/g, ' ');

    const risks=[];
    if(/\\(?:includegraphics|begin\{tikzpicture)/.test(body)) risks.push('Figure replaced');
    if(/\$|\\(?:\[|begin\{(?:equation|align)|frac)/.test(body)) risks.push('Check equation formatting');
    if(/\\(?:pause|only|uncover|onslide)|<\d+-/.test(body))risks.push('Overlay steps flattened');
    if(/\\begin\{(?:tabular|columns|table)/.test(body))risks.push('Layout flattened');
    if(texToText(body).length>400||(body.match(/\\item\b/g)||[]).length>14)risks.push('Long text may be cut');
    const bullets = [];
    let work = body.replace(/\\begin\{tikzpicture\}[\s\S]*?\\end\{tikzpicture\}/g, () => {
      skippedBlocks += 1;
      return '\n[TikZ diagram — see the PDF for the rendered figure]\n';
    });
    work = work.replace(/\\includegraphics(?:\[[^\]]*\])?\{([^{}]*)\}/g, (_all, f) => {
      skippedBlocks += 1;
      return `\n[Figure: ${f} — see the PDF]\n`;
    });
    // Strip structural wrappers, keep their text.
    work = work
      .replace(/\\begin\{(columns|column|block|exampleblock|alertblock|theorem|lemma|definition|proof|center|figure|table|tabular|array|matrix|pmatrix|bmatrix|align|gather|equation|itemize|enumerate|description|overlay|only|visible|uncover|action|pause)\*?\}(?:\[[^\]]*\])?(?:\{[^{}]*\})?/g, '\n')
      .replace(/\\end\{(columns|column|block|exampleblock|alertblock|theorem|lemma|definition|proof|center|figure|table|tabular|array|matrix|pmatrix|bmatrix|align|gather|equation|itemize|enumerate|description|overlay|only|visible|uncover|action)\*?\}/g, '\n');

    if (/\\item\b/.test(work)) {
      const chunks = work.split(/\\item\b(?:\[[^\]]*\])?/);
      chunks.forEach((chunk, idx) => {
        const lines = chunk.split(/\n\s*\n/).map((s) => texToText(s)).filter(Boolean);
        for (const line of lines) {
          if (idx === 0 && bullets.length === 0 && line.length < 240) bullets.push(line);
          else bullets.push(line);
          if (bullets.length >= 14) break;
        }
      });
    } else {
      for (const para of work.split(/\n\s*\n/)) {
        const line = texToText(para);
        if (line) bullets.push(line.slice(0, 400));
        if (bullets.length >= 14) break;
      }
    }
    const scrub = (t) => t.replace(/\\[a-zA-Z]+/g, ' ').replace(/\s+/g, ' ').trim();
    frames.push({
      risks, title: scrub(title) || 'Untitled',
      bullets: bullets.map((b) => scrub(b).slice(0, 400)).filter(Boolean),
    });
  }
  return { frames, skippedBlocks };
}

function textShape(id, name, x, y, cx, cy, paras) {
  const pXml = paras.map((p) => {
    const bullet = p.bullet ? '<a:buClrTx/><a:buSzTx/><a:buFontTx/><a:buChar char="•"/>' : '';
    return `      <a:p><a:pPr lvl="${p.lvl || 0}">${bullet}</a:pPr><a:r><a:rPr lang="en-US" sz="${p.sz}"${p.bold ? ' b="1"' : ''}/><a:t>${xmlEsc(p.text)}</a:t></a:r></a:p>`;
  }).join('\n');
  return `    <p:sp>
      <p:nvSpPr><p:cNvPr id="${id}" name="${name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="${x}" y="${y}"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
      <p:txBody><a:bodyPr wrap="square"><a:normAutofit/></a:bodyPr><a:lstStyle/>
${pXml}
      </p:txBody>
    </p:sp>`;
}

function slideXmlFull(frame) {
  if(frame.image){
    const scale=Math.min(12192000/frame.w,6858000/frame.h);
    const cx=Math.round(frame.w*scale),cy=Math.round(frame.h*scale);
    const picture='<p:pic><p:nvPicPr><p:cNvPr id="2" name="PDF page" descr="'+xmlEsc(frame.title)+'"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr><a:xfrm><a:off x="'+Math.round((12192000-cx)/2)+'" y="'+Math.round((6858000-cy)/2)+'"/><a:ext cx="'+cx+'" cy="'+cy+'"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>';
    return slideXmlFull({title:'',bullets:[]}).replace(/<p:sp>[\s\S]*<\/p:sp>/,()=>picture);
  }
  const paras = frame.bullets.map((b) => ({ text: b, sz: 2000, bullet: true }));
  if (!paras.length) paras.push({ text: '(no readable text on this frame — see the PDF)', sz: 1600 });
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
${textShape(2, 'Title', 457200, 274320, 11277600, 914400, [{ text: frame.title, sz: 3200, bold: true }])}
${textShape(3, 'Content', 457200, 1371600, 11277600, 5029200, paras)}
    </p:spTree>
  </p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sld>
`;
}

const THEME = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="AcadEng">
  <a:themeElements>
    <a:clrScheme name="AcadEng">
      <a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>
      <a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>
      <a:dk2><a:srgbClr val="1F497D"/></a:dk2>
      <a:lt2><a:srgbClr val="EEECE1"/></a:lt2>
      <a:accent1><a:srgbClr val="2C5E2A"/></a:accent1>
      <a:accent2><a:srgbClr val="D4A464"/></a:accent2>
      <a:accent3><a:srgbClr val="0D3C4B"/></a:accent3>
      <a:accent4><a:srgbClr val="8064A2"/></a:accent4>
      <a:accent5><a:srgbClr val="4BACC6"/></a:accent5>
      <a:accent6><a:srgbClr val="F79646"/></a:accent6>
      <a:hlink><a:srgbClr val="0000FF"/></a:hlink>
      <a:folHlink><a:srgbClr val="800080"/></a:folHlink>
    </a:clrScheme>
    <a:fontScheme name="Office"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont><a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>
    <a:fmtScheme name="Office"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst><a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="38100"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst><a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst><a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme>
  </a:themeElements>
</a:theme>
`;

export function buildPptx(frames) {
  const slideParts = frames.map((f, i) => ({ name: `ppt/slides/slide${i + 1}.xml`, data: Buffer.from(slideXmlFull(f), 'utf8') }));
  const overrides = frames.map((_, i) => `  <Override PartName="/ppt/slides/slide${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>`).join('\n');
  const contentTypes = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="png" ContentType="image/png"/>\n  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
  <Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
  <Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
  <Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
${overrides}
</Types>
`;
  const sldLst = frames.map((_, i) => `      <p:sldId id="${256 + i}" r:id="rId${i + 2}"/>`).join('\n');
  const presRels = frames.map((_, i) => `  <Relationship Id="rId${i + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide${i + 1}.xml"/>`).join('\n');
  const presentation = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>
  <p:sldIdLst>
${sldLst}
  </p:sldIdLst>
  <p:sldSz cx="12192000" cy="6858000"/>
  <p:notesSz cx="6858000" cy="9144000"/>
</p:presentation>
`;
  const master = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
  <p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>
  <p:txStyles><p:titleStyle/><p:bodyStyle/><p:otherStyle/></p:txStyles>
</p:sldMaster>
`;
  const layout = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1">
  <p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>
`;
  const rels = (inner) => `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n${inner}\n</Relationships>\n`;
  const entries = [
    { name: '[Content_Types].xml', data: Buffer.from(contentTypes, 'utf8') },
    { name: '_rels/.rels', data: Buffer.from(rels('  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'), 'utf8') },
    { name: 'ppt/presentation.xml', data: Buffer.from(presentation, 'utf8') },
    {
      name: 'ppt/_rels/presentation.xml.rels',
      data: Buffer.from(rels(`  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>\n${presRels}`), 'utf8'),
    },
    { name: 'ppt/slideMasters/slideMaster1.xml', data: Buffer.from(master, 'utf8') },
    { name: 'ppt/slideMasters/_rels/slideMaster1.xml.rels', data: Buffer.from(rels('  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>\n  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'), 'utf8') },
    { name: 'ppt/slideLayouts/slideLayout1.xml', data: Buffer.from(layout, 'utf8') },
    { name: 'ppt/slideLayouts/_rels/slideLayout1.xml.rels', data: Buffer.from(rels('  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'), 'utf8') },
    { name: 'ppt/theme/theme1.xml', data: Buffer.from(THEME, 'utf8') },
    ...slideParts,
    ...frames.flatMap((f,i)=>f.image?[{name:'ppt/media/page'+i+'.png',data:f.image}]:[]),
    ...frames.map((_, i) => ({
      name: `ppt/slides/_rels/slide${i + 1}.xml.rels`,
      data: Buffer.from(rels('  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'+(frames[i].image?'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/page'+i+'.png"/>':'')), 'utf8'),
    })),
  ];
  return buildZip(entries);
}

export async function collectPptx(repoRoot, codeRaw, lectureId, mode) {
  const { lectures } = await lectureArtifacts(repoRoot, codeRaw);
  const wanted = String(lectureId || '').trim().toLowerCase();
  const lecture = lectures.find((l) => l.id.toLowerCase() === wanted || String(l.number).toLowerCase() === wanted || String(l.number).padStart(2, '0') === wanted);
  if (!lecture) throw new HttpError(404, `Lecture "${lectureId}" was not found in ${codeRaw}.`);
  const slidesTex = (lecture.artifacts?.slides || []).find((p) => /\.tex$/i.test(p));
  if (!slidesTex) throw new HttpError(409, `Lecture ${lecture.id} has no slide source to convert — build slides in step 3 first.`);
  let tex;
  try {
    tex = await fs.readFile(resolveWithin(repoRoot, slidesTex), 'utf8');
  } catch {
    throw new HttpError(404, `Slide source ${slidesTex} could not be read.`);
  }
  const { frames, skippedBlocks } = parseFrames(tex);
  if (!frames.length) throw new HttpError(409, `No frames parsed from ${slidesTex} — nothing to convert.`);
  const rel=slidesTex.replace(/\.tex$/i,'.pdf'),pdf=local(repoRoot,rel);
  const current=(await fs.stat(pdf).catch(()=>null))?.mtimeMs >= (await fs.stat(local(repoRoot,slidesTex))).mtimeMs;
  if(mode==='review')return {frames,skippedBlocks,pdf:current?rel:''};
  if(mode==='pages'){
    if(!current)throw new HttpError(409,'Compile the current PDF first.');
    const dir=await fs.mkdtemp(path.join(os.tmpdir(),'ae-pages-'));
    try{
      await runTool('pdftoppm',['-scale-to','1600','-png',pdf,path.join(dir,'slide')],{timeout:180000});
      const names=(await fs.readdir(dir)).filter(n=>n.endsWith('.png')).sort((a,b)=>a.localeCompare(b,'en',{numeric:true}));
      if(!names.length)throw new HttpError(409,'No PDF pages found.');
      const pages=[];
      for(const name of names){
        const image=await fs.readFile(path.join(dir,name));
        pages.push({image,w:image.readUInt32BE(16),h:image.readUInt32BE(20),title:'Lecture page '+(pages.length+1)});
      }
      return {buffer:buildPptx(pages),filename:codeRaw+'-'+lecture.id+'-pages.pptx',slides:pages.length};
    }finally{await fs.rm(dir,{recursive:true,force:true});}
  }
  return {
    buffer: buildPptx(frames),
    filename: `${String(lecture.code || codeRaw).toUpperCase()}-${lecture.id}.pptx`,
    slides: frames.length,
    skippedBlocks,
  };
}
