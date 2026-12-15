/**
 * Acadexa Beta marketing homepage (/): release configuration.
 *
 * Download URLs default to the local `/downloads/[os]` route, which streams
 * the built installers from `desktop/dist/` when running from this repo.
 * For a public deploy, set these build-time env vars to your GitHub Release
 * (or CDN) URLs instead — no code change needed:
 *
 *   NEXT_PUBLIC_DOWNLOAD_MAC_URL=https://github.com/<owner>/<repo>/releases/download/v1.0.0/Acadexa-1.0.0-arm64.dmg
 *   NEXT_PUBLIC_DOWNLOAD_WIN_URL=https://github.com/<owner>/<repo>/releases/download/v1.0.0/Acadexa%20Setup%201.0.0.exe
 *
 * Update version, sizes and hashes when you cut a new beta build:
 *   shasum -a 256 desktop/dist/Acadexa-1.0.0-arm64.dmg desktop/dist/Acadexa-1.0.0-x64.dmg "desktop/dist/Acadexa Setup 1.0.0.exe"
 */
export const BETA_VERSION = '1.0.0';
export const BETA_LABEL = 'Beta 1.0';
export const FEEDBACK_EMAIL = 'auqib92@gmail.com';

export interface PlatformDownload {
  os: 'mac' | 'win';
  file: string;
  url: string;
  size: string;
  sizeBytes: number;
  sha256: string;
  requirement: string;
  cta: string;
}

export const DOWNLOADS: Record<'mac' | 'win' | 'macX64', PlatformDownload> = {
  mac: {
    os: 'mac',
    file: 'Acadexa-1.0.0-arm64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MAC_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/v1.0.0-beta.1/Acadexa-1.0.0-arm64.dmg',
    size: '195 MB',
    sizeBytes: 204362106,
    sha256: '5453de074ec4bb32c73d405fc10dd489660c3a7e5f503d1b619ff91ed4f1d27f',
    requirement: 'Apple Silicon · macOS 12 or later · .dmg',
    cta: 'Download for macOS',
  },
  win: {
    os: 'win',
    file: 'Acadexa Setup 1.0.0.exe',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_WIN_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/v1.0.0-beta.1/Acadexa.Setup.1.0.0.exe',
    size: '193 MB',
    sizeBytes: 202799590,
    sha256: '22948cceebd3661a7d1aaea897d00d787bbd3080102f71488a74e4973d0130f9',
    requirement: 'Windows 10 / 11 · 64-bit · .exe installer',
    cta: 'Download for Windows',
  },
  macX64: {
    os: 'mac',
    file: 'Acadexa-1.0.0-x64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MACX64_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/v1.0.0-beta.1/Acadexa-1.0.0-x64.dmg',
    size: '216 MB',
    sizeBytes: 226959860,
    sha256: '078a650bca00fd401f94a37a0f5e3a3c0d28feefa106fb424c7b69d572631e2b',
    requirement: 'Intel Mac · macOS 12 or later · .dmg',
    cta: 'Download for Intel Mac',
  },
};
