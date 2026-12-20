import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { findOnPath } from './runners/base.js';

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
  return () => {
    for (const [file, version] of videos(dir, lecture)) {
      if (before.get(file) === version) continue;
      const probe = findOnPath('ffprobe');
      if (!probe) return 'Install FFprobe to verify the rendered video.';
      try {
        const data = JSON.parse(execFileSync(probe, ['-v', 'error', '-show_entries',
          'stream=codec_type:format=duration', '-of', 'json', file], { timeout: 5000, windowsHide: true }));
        const types = new Set(data.streams.map(s => s.codec_type));
        if (Number(data.format.duration) > 0 && ['video', 'audio', 'subtitle'].every(t => types.has(t))) return null;
      } catch { /* An unreadable or partial file cannot satisfy this job. */ }
      return 'The MP4 could not be verified. Check its duration, video, audio and selectable captions.';
    }
    return 'No new explainer MP4 was saved in Videos/' + course + '/. Check the render log and Voice & Video setup.';
  };
}
