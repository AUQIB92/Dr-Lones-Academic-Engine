// Usage: node scripts/sync-installers.mjs /path/to/release 1.0.3
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';
const [, , dir, version] = process.argv;
if (!dir || !/^\d+\.\d+\.\d+$/.test(version)) throw Error('Provide a release directory and version');
const names = {
  mac: `AcadEng-${version}-arm64.dmg`,
  macX64: `AcadEng-${version}-x64.dmg`,
  win: `AcadEng.Setup.${version}.exe`,
  linux: `AcadEng-${version}.AppImage`,
  linuxDeb: `acadeng-desktop_${version}_amd64.deb`,
  linuxArm: `AcadEng-${version}-arm64.AppImage`,
  linuxArmDeb: `acadeng-desktop_${version}_arm64.deb`,
};
const files = {};
for (const [key, file] of Object.entries(names)) {
  const hash = createHash('sha256');
  let sizeBytes = 0;
  for await (const part of createReadStream(join(dir, file))) {
    hash.update(part);
    sizeBytes += part.length;
  }
  if (!sizeBytes) throw Error('Empty installer ' + file);
  files[key] = { file, sizeBytes, sha256: hash.digest('hex') };
}
await writeFile(new URL('../lib/installers.json', import.meta.url), JSON.stringify({ version, files }, null, 2) + '\n');
