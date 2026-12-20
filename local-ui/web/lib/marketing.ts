/**
 * AcadEng Beta marketing homepage (/): release configuration.
 *
 * Download URLs default to the local `/downloads/[os]` route, which streams
 * the built installers from `desktop/dist/` when running from this repo.
 * For a public deploy, set these build-time env vars to your GitHub Release
 * (or CDN) URLs instead — no code change needed:
 *
 *   NEXT_PUBLIC_DOWNLOAD_MAC_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.10/AcadEng-1.0.0-arm64.dmg
 *   NEXT_PUBLIC_DOWNLOAD_WIN_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.10/AcadEng.Setup.1.0.0.exe
 *
 * Values below are synced (2026-12-20) to the public desktop-v1.0.0-beta.10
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
    sizeBytes: 220161119,
    sha256: 'a70bd9b1b579df00cf48603aba02156e0cd7e4e2ce940d82deb95988a5d93e98',
    requirement: 'Apple Silicon · macOS 12 or later · .dmg',
    cta: 'Download for macOS',
  },
  win: {
    os: 'win',
    file: 'AcadEng Setup 1.0.0.exe',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_WIN_URL || '/downloads/win',
    size: '174 MB',
    sizeBytes: 215440264,
    sha256: '03b4c92380a04b342843ec3ae2ae0e1fbc060a1515cc0179dac61fb5a0314d69',
    requirement: 'Windows 10 / 11 · 64-bit · .exe installer',
    cta: 'Download for Windows',
  },
  macX64: {
    os: 'mac',
    file: 'AcadEng-1.0.0-x64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MACX64_URL || '/downloads/mac-x64',
    size: '184 MB',
    sizeBytes: 228476454,
    sha256: '625bb544d7c3e07190d2abb41222e5ce95fee41078a1f620195e48f0ac9dc9e8',
    requirement: 'Intel Mac · macOS 12 or later · .dmg',
    cta: 'Download for Intel Mac',
  },
  linux: {
    os: 'linux',
    file: 'AcadEng-1.0.0.AppImage',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_URL || '/downloads/linux',
    size: '190 MB',
    sizeBytes: 231518653,
    sha256: '5275aa7925ee76448a0cc3fcedde47a04414cada33585ecd99754f07df555121',
    requirement: 'Linux 64-bit · portable AppImage — no install, run it anywhere',
    cta: 'Download for Linux (.AppImage)',
  },
  linuxDeb: {
    os: 'linux',
    file: 'acadeng-desktop_1.0.0_amd64.deb',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_DEB_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/desktop-v1.0.0-beta.10/acadeng-desktop_1.0.0_amd64.deb',
    size: '157 MB',
    sizeBytes: 195380248,
    sha256: 'e6fd24869e30246e049d2deb3dcd2b93ab7e6aa8808786749f14bd7f7ece4a7b',
    requirement: 'Linux 64-bit · Debian/Ubuntu package (.deb)',
    cta: 'Download .deb',
  },
};
