/**
 * AcadEng Beta marketing homepage (/): release configuration.
 *
 * Download URLs default to the local `/downloads/[os]` route, which streams
 * the built installers from `desktop/dist/` when running from this repo.
 * For a public deploy, set these build-time env vars to your GitHub Release
 * (or CDN) URLs instead — no code change needed:
 *
 *   NEXT_PUBLIC_DOWNLOAD_MAC_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.7/AcadEng-1.0.0-arm64.dmg
 *   NEXT_PUBLIC_DOWNLOAD_WIN_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.7/AcadEng.Setup.1.0.0.exe
 *
 * Values below are synced (2026-12-20) to the public desktop-v1.0.0-beta.7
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
    sizeBytes: 187738563,
    sha256: '41b60126a49390dcdf045216329ecae117488630882953606481cac27e955028',
    requirement: 'Apple Silicon · macOS 12 or later · .dmg',
    cta: 'Download for macOS',
  },
  win: {
    os: 'win',
    file: 'AcadEng Setup 1.0.0.exe',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_WIN_URL || '/downloads/win',
    size: '174 MB',
    sizeBytes: 182848838,
    sha256: '4b0495b30f40eed8020f802c179ad66087ce0ca2cf77583f49b274c364efdcb3',
    requirement: 'Windows 10 / 11 · 64-bit · .exe installer',
    cta: 'Download for Windows',
  },
  macX64: {
    os: 'mac',
    file: 'AcadEng-1.0.0-x64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MACX64_URL || '/downloads/mac-x64',
    size: '184 MB',
    sizeBytes: 192584767,
    sha256: '3a67ffe9a4aebf8d5235d706fe6ea0bb5a8ec8bc95b4605f17ef6f7c4a73b147',
    requirement: 'Intel Mac · macOS 12 or later · .dmg',
    cta: 'Download for Intel Mac',
  },
  linux: {
    os: 'linux',
    file: 'AcadEng-1.0.0.AppImage',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_URL || '/downloads/linux',
    size: '190 MB',
    sizeBytes: 199741963,
    sha256: 'f1bf8e98a89b2a2df58ee1b377a963609a5901186a6b4e9c7fc02f42aa867385',
    requirement: 'Linux 64-bit · portable AppImage — no install, run it anywhere',
    cta: 'Download for Linux (.AppImage)',
  },
  linuxDeb: {
    os: 'linux',
    file: 'acadeng-desktop_1.0.0_amd64.deb',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_DEB_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/desktop-v1.0.0-beta.7/acadeng-desktop_1.0.0_amd64.deb',
    size: '157 MB',
    sizeBytes: 164584360,
    sha256: '736ae98eb63021b368b387e4d46e020b78e2934d7cb7496e368f45c6fd69b6fb',
    requirement: 'Linux 64-bit · Debian/Ubuntu package (.deb)',
    cta: 'Download .deb',
  },
};
