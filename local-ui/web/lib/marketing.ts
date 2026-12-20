import release from './installers.json';

export const BETA_VERSION = release.version;
export const BETA_LABEL = `Beta ${BETA_VERSION}`;
export const FEEDBACK_EMAIL = 'auqib92@gmail.com';
const base = `https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/acadeng-v${BETA_VERSION}/`;

function download(key: keyof typeof release.files, os: 'mac' | 'win' | 'linux', route: string, requirement: string, cta: string) {
  const asset = release.files[key];
  return {
    ...asset, os, requirement, cta,
    url: '/downloads/' + route,
    releaseUrl: base + asset.file,
    size: Math.round(asset.sizeBytes / 1_000_000) + ' MB',
  };
}

export type PlatformDownload = ReturnType<typeof download>;
export const DOWNLOADS = {
  mac: download('mac', 'mac', 'mac', 'Apple Silicon · macOS 12 or later · .dmg', 'Mac · Apple Silicon'),
  macX64: download('macX64', 'mac', 'mac-x64', 'Intel · macOS 12 or later · .dmg', 'Mac · Intel'),
  win: download('win', 'win', 'win', 'Windows 10 / 11 · x64 installer', 'Download for Windows'),
  linux: download('linux', 'linux', 'linux', 'Choose your processor and package format.', 'Linux x64 · AppImage'),
  linuxDeb: download('linuxDeb', 'linux', 'linux-deb', 'Debian / Ubuntu', 'Linux x64 · .deb'),
  linuxArm: download('linuxArm', 'linux', 'linux-arm64', 'Portable AppImage', 'Linux ARM64 · AppImage'),
  linuxArmDeb: download('linuxArmDeb', 'linux', 'linux-arm64-deb', 'Debian / Ubuntu', 'Linux ARM64 · .deb'),
};
