import fs from 'node:fs';
import path from 'node:path';
import { promisify } from 'node:util';
import { execFile } from 'node:child_process';
import { findOnPath } from './runners/base.js';

const run = promisify(execFile);

export async function verifyMedia(file) {
  const probe = findOnPath('ffprobe'), ffmpeg = findOnPath('ffmpeg');
  if (!probe || !ffmpeg) return 'Install FFmpeg and FFprobe to verify video.';
  const {stdout} = await run(probe, ['-v','error','-show_entries','stream=codec_type,duration,width,height','-of','json',file], {timeout:15000});
  const tracks = JSON.parse(stdout).streams;
  const video = tracks.find(s=>s.codec_type==='video'), audio = tracks.find(s=>s.codec_type==='audio');
  if (!video?.width || !video.height || !(+video.duration>0) || !(+audio?.duration>0) || !tracks.some(s=>s.codec_type==='subtitle'))
    return 'Missing video, narration or selectable captions.';
  if (Math.abs(video.duration-audio.duration) > 0.1) return 'Video and narration lengths differ by over 100 ms. Check the last scene.';
  const {stdout: captions} = await run(ffmpeg,['-v','error','-i',file,'-map','0:s:0','-f','srt','-'],{timeout:20000});
  let last=0;
  const seconds = t => t.split(':').reduce((sum,x)=>sum*60+Number(x.replace(',','.')),0);
  const cues=captions.trim().split(/\r?\n\s*\r?\n/);
  for (const cue of cues) {
    const m=cue.match(/(\d+:\d+:\d+,\d+) --> (\d+:\d+:\d+,\d+)\s*\n([\s\S]+)/);
    if (!m || !m[3].trim()) return 'Empty or invalid caption track.';
    const start=seconds(m[1]), end=seconds(m[2]);
    if (start<last-0.002 || end<=start || end>Number(video.duration)+0.1) return 'Caption overlap or invalid timing near '+start.toFixed(2)+'s.';
    last=end;
  }
  const {stderr} = await run(ffmpeg,['-nostdin','-v','info','-nostats','-xerror','-i',file,'-map','0:v:0','-map','0:a:0',
    '-vf','blackdetect=d=1.5:pix_th=0.03','-af','volumedetect','-f','null','-'],{timeout:180000});
  const blank = stderr.match(/black_start:([\d.]+)/);
  if (blank) return 'Blank video for at least 1.5 seconds near '+blank[1]+'s. Repair that scene.';
  const peak = stderr.match(/max_volume: ([-\d.]+) dB/);
  if (!peak || Number(peak[1]) < -55) return 'Narration appears silent. Check the selected voice.';
  return null;
}

function videos(dir, lecture) {
  const files = new Map();
  try {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (!entry.isFile() || !/\.mp4$/i.test(entry.name)) continue;
      if (lecture && entry.name.toLowerCase() !== (lecture + '-explainer.mp4').toLowerCase()) continue;
      const file = path.join(dir, entry.name);
      const stat = fs.statSync(file);
      if (stat.size) files.set(file, [stat.ino, stat.size, stat.ctimeMs].join('/'));
    }
  } catch { /* Directory may not exist until the first render. */ }
  return files;
}

export function videoOutputCheck(root, course, lecture) {
  if (!/^[a-z0-9_-]+$/i.test(course)) return () => 'Invalid video course folder.';
  const dir = path.join(root, 'Videos', course);
  const before = videos(dir, lecture);
  return async () => {
    for (const [file, version] of videos(dir, lecture)) {
      if (before.get(file) === version) continue;
      try { return await verifyMedia(file); } catch { /* incomplete or unreadable */ }
      return 'The MP4 could not be verified. Check its duration, video, audio and selectable captions.';
    }
    return 'No new explainer MP4 was saved in Videos/' + course + '/. Check the render log and Voice & Video setup.';
  };
}
