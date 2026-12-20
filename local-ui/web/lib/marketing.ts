/**
 * AcadEng Beta marketing homepage (/): release configuration.
 *
 * Download URLs default to the local `/downloads/[os]` route, which streams
 * the built installers from `desktop/dist/` when running from this repo.
 * For a public deploy, set these build-time env vars to your GitHub Release
 * (or CDN) URLs instead — no code change needed:
 *
 *   NEXT_PUBLIC_DOWNLOAD_MAC_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.9/AcadEng-1.0.0-arm64.dmg
 *   NEXT_PUBLIC_DOWNLOAD_WIN_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.9/AcadEng.Setup.1.0.0.exe
 *
 * Values below are synced (2026-12-20) to the public desktop-v1.0.0-beta.9
 * GitHub Release assets — the files the live homepage actually serves
 * (verified against the release SHA256SUMS.txt). The local desktop/dist/
 * builds may differ; resync sizes/hashes from the release digests whenever
 * a new beta is published. Note the CI Intel asset is named
 * AcadEng-1.0.0.dmg (no -x64 suffix) — point DOWNLOAD_MAC_X64_URL at it:
 *   shasum -a 256 desktop/dist/AcadEng-1.0.0-arm64.dmg desktop/dist/AcadEng-1.0.0-x64.dmg "desktop/dist/AcadEng Setup 1.0.0.exe"
 */
export const BETA_VERSION = '1.0.0';
export const BETA_LABEL = 'Beta 1.0';
export const FEEDBACK_EMAIL = 'auqib92@gmail.com';

export interface PlatformDownload {
  os: 'mac' | 'win' | 'linux';
  file: string;
  url: string;
  size: string;
  sizeBytes: number;
  sha256: string;
  requirement: string;
  cta: string;
}

export const DOWNLOADS: Record<'mac' | 'win' | 'macX64' | 'linux' | 'linuxDeb', PlatformDownload> = {
  mac: {
    os: 'mac',
    file: 'AcadEng-1.0.0-arm64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MAC_URL || '/downloads/mac',
    size: '179 MB',
    sizeBytes: 186625726,
    sha256: '14825df2c8299ca5b8ef400175202882493387712e455f0b54b89609367d31ea',
    requirement: 'Apple Silicon · macOS 12 or later · .dmg',
    cta: 'Download for macOS',
  },
  win: {
    os: 'win',
    file: 'AcadEng Setup 1.0.0.exe',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_WIN_URL || '/downloads/win',
    size: '174 MB',
    sizeBytes: 182851819,
    sha256: '19a5ab507e37abb212be5ffbc8e4c0bf3b581f90548a86b7c81bc1e863b75f93',
    requirement: 'Windows 10 / 11 · 64-bit · .exe installer',
    cta: 'Download for Windows',
  },
  macX64: {
    os: 'mac',
    file: 'AcadEng-1.0.0-x64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MACX64_URL || '/downloads/mac-x64',
    size: '184 MB',
    sizeBytes: 194977010,
    sha256: '689b1297c3f24a3c8c5bba2e7841bc7199591af90371080dacff4938ab4501da',
    requirement: 'Intel Mac · macOS 12 or later · .dmg',
    cta: 'Download for Intel Mac',
  },
  linux: {
    os: 'linux',
    file: 'AcadEng-1.0.0.AppImage',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_URL || '/downloads/linux',
    size: '190 MB',
    sizeBytes: 199742003,
    sha256: '42a331556f3c726c70f1efdfc689ef00e08b6c72e02d5a9884e9ad8c87a289d1',
    requirement: 'Linux 64-bit · portable AppImage — no install, run it anywhere',
    cta: 'Download for Linux (.AppImage)',
  },
  linuxDeb: {
    os: 'linux',
    file: 'acadeng-desktop_1.0.0_amd64.deb',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_DEB_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/desktop-v1.0.0-beta.9/acadeng-desktop_1.0.0_amd64.deb',
    size: '157 MB',
    sizeBytes: 164586992,
    sha256: '7ada08c4a09b11834cebeb21c69215e36b9ad442ba6ab591e165af0d78bf8147',
    requirement: 'Linux 64-bit · Debian/Ubuntu package (.deb)',
    cta: 'Download .deb',
  },
};
