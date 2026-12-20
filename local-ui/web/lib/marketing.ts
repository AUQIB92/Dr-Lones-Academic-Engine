/**
 * AcadEng Beta marketing homepage (/): release configuration.
 *
 * Download URLs default to the local `/downloads/[os]` route, which streams
 * the built installers from `desktop/dist/` when running from this repo.
 * For a public deploy, set these build-time env vars to your GitHub Release
 * (or CDN) URLs instead — no code change needed:
 *
 *   NEXT_PUBLIC_DOWNLOAD_MAC_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.2-beta.1/AcadEng-1.0.2-arm64.dmg
 *   NEXT_PUBLIC_DOWNLOAD_WIN_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.2-beta.1/AcadEng.Setup.1.0.2.exe
 *
 * Values below are synced (2026-12-20) to the public desktop-v1.0.2-beta.1
 * GitHub Release assets — the files the live homepage actually serves
 * (verified against the release SHA256SUMS.txt). The local desktop/dist/
 * builds may differ; resync sizes/hashes from the release digests whenever
 * a new beta is published. Note the CI Intel asset is named
 * AcadEng-1.0.2-x64.dmg (with -x64 suffix) — point DOWNLOAD_MAC_X64_URL at it:
 *   shasum -a 256 desktop/dist/AcadEng-1.0.2-arm64.dmg desktop/dist/AcadEng-1.0.2-x64.dmg "desktop/dist/AcadEng Setup 1.0.2.exe"
 */
export const BETA_VERSION = '1.0.2';
export const BETA_LABEL = 'Beta 1.0.2';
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
    file: 'AcadEng-1.0.2-arm64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MAC_URL || '/downloads/mac',
    size: '214 MB',
    sizeBytes: 224554665,
    sha256: 'b249c572cadbc11557d386fa12b8bd5655899846b5fe40d114a9f773c4b82c4e',
    requirement: 'Apple Silicon · macOS 12 or later · .dmg',
    cta: 'Download for macOS',
  },
  win: {
    os: 'win',
    file: 'AcadEng Setup 1.0.2.exe',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_WIN_URL || '/downloads/win',
    size: '203 MB',
    sizeBytes: 212952751,
    sha256: '13a74e8a46b2af35b8f77486475656bf8c62ba248d0dd25106a662ea2b03072a',
    requirement: 'Windows 10 / 11 · 64-bit · .exe installer',
    cta: 'Download for Windows',
  },
  macX64: {
    os: 'mac',
    file: 'AcadEng-1.0.2-x64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MACX64_URL || '/downloads/mac-x64',
    size: '222 MB',
    sizeBytes: 232925141,
    sha256: '23be73ef609e47cd1a28a87e550bbc90723d5dbdf434f956e8a9f6dec3603aef',
    requirement: 'Intel Mac · macOS 12 or later · .dmg',
    cta: 'Download for Intel Mac',
  },
  linux: {
    os: 'linux',
    file: 'AcadEng-1.0.2.AppImage',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_URL || '/downloads/linux',
    size: '222 MB',
    sizeBytes: 232755759,
    sha256: '10c9c74b537c773847d1defe05e3d45f839c508375adcc9e75dd375be0c1cdc1',
    requirement: 'Linux 64-bit · portable AppImage — no install, run it anywhere',
    cta: 'Download for Linux (.AppImage)',
  },
  linuxDeb: {
    os: 'linux',
    file: 'acadeng-desktop_1.0.2_amd64.deb',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_DEB_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/desktop-v1.0.2-beta.1/acadeng-desktop_1.0.2_amd64.deb',
    size: '197 MB',
    sizeBytes: 206051404,
    sha256: 'd20d83a8f2b9c46f799e177e6e1ee1e23e251ff9314c7d767671021d609c99f3',
    requirement: 'Linux 64-bit · Debian/Ubuntu package (.deb)',
    cta: 'Download .deb',
  },
};
