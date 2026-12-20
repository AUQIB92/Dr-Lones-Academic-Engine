/**
 * AcadEng Beta marketing homepage (/): release configuration.
 *
 * Download URLs default to the local `/downloads/[os]` route, which streams
 * the built installers from `desktop/dist/` when running from this repo.
 * For a public deploy, set these build-time env vars to your GitHub Release
 * (or CDN) URLs instead — no code change needed:
 *
 *   NEXT_PUBLIC_DOWNLOAD_MAC_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.3/AcadEng-1.0.0-arm64.dmg
 *   NEXT_PUBLIC_DOWNLOAD_WIN_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.3/AcadEng.Setup.1.0.0.exe
 *
 * Values below are synced (2026-12-20) to the public desktop-v1.0.0-beta.3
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
    sizeBytes: 187628609,
    sha256: '200a762675e4b9df14c379ee89d9c850c00666ea881b668bb2a66b70df83763c',
    requirement: 'Apple Silicon · macOS 12 or later · .dmg',
    cta: 'Download for macOS',
  },
  win: {
    os: 'win',
    file: 'AcadEng Setup 1.0.0.exe',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_WIN_URL || '/downloads/win',
    size: '174 MB',
    sizeBytes: 182786886,
    sha256: '83ebd702fb9596bcce9daf591bbd2c884cd95590921ff5f67d1362007392ba8e',
    requirement: 'Windows 10 / 11 · 64-bit · .exe installer',
    cta: 'Download for Windows',
  },
  macX64: {
    os: 'mac',
    file: 'AcadEng-1.0.0-x64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MACX64_URL || '/downloads/mac-x64',
    size: '184 MB',
    sizeBytes: 192503494,
    sha256: '1039e0c0c8f6f609397a01fc13dde371f7377ed9ffda744ff856b746f49fbae2',
    requirement: 'Intel Mac · macOS 12 or later · .dmg',
    cta: 'Download for Intel Mac',
  },
  linux: {
    os: 'linux',
    file: 'AcadEng-1.0.0.AppImage',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/desktop-v1.0.0-beta.3/AcadEng-1.0.0.AppImage',
    size: '190 MB',
    sizeBytes: 199672290,
    sha256: '0b81d42ca6b03904f4357b18612d0e6387c0b429181bddd97d21643afbcce3a2',
    requirement: 'Linux 64-bit · portable AppImage — no install, run it anywhere',
    cta: 'Download for Linux (.AppImage)',
  },
  linuxDeb: {
    os: 'linux',
    file: 'acadeng-desktop_1.0.0_amd64.deb',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_DEB_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/desktop-v1.0.0-beta.3/acadeng-desktop_1.0.0_amd64.deb',
    size: '157 MB',
    sizeBytes: 164525740,
    sha256: '785eb6f4d0bad2ff0ff4d68eb94991029e4ad52d2df05083835373bdca067342',
    requirement: 'Linux 64-bit · Debian/Ubuntu package (.deb)',
    cta: 'Download .deb',
  },
};
