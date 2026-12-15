/**
 * AcadEng Beta marketing homepage (/): release configuration.
 *
 * Download URLs default to the local `/downloads/[os]` route, which streams
 * the built installers from `desktop/dist/` when running from this repo.
 * For a public deploy, set these build-time env vars to your GitHub Release
 * (or CDN) URLs instead — no code change needed:
 *
 *   NEXT_PUBLIC_DOWNLOAD_MAC_URL=https://github.com/<owner>/<repo>/releases/download/v1.0.0-beta.2/AcadEng-1.0.0-arm64.dmg
 *   NEXT_PUBLIC_DOWNLOAD_WIN_URL=https://github.com/<owner>/<repo>/releases/download/v1.0.0-beta.2/AcadEng.Setup.1.0.0.exe
 *
 * Update version, sizes and hashes when you cut a new beta build:
 *   shasum -a 256 desktop/dist/AcadEng-1.0.0-arm64.dmg desktop/dist/AcadEng-1.0.0-x64.dmg "desktop/dist/AcadEng Setup 1.0.0.exe"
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
    file: 'AcadEng-1.0.0-arm64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MAC_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/v1.0.0-beta.2/AcadEng-1.0.0-arm64.dmg',
    size: '203 MB',
    sizeBytes: 213276423,
    sha256: '06d678d56a352cce8f54d5cd41ed77df1bb52661bf825a1e3310460ff97f34f8',
    requirement: 'Apple Silicon · macOS 12 or later · .dmg',
    cta: 'Download for macOS',
  },
  win: {
    os: 'win',
    file: 'AcadEng Setup 1.0.0.exe',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_WIN_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/v1.0.0-beta.2/AcadEng.Setup.1.0.0.exe',
    size: '193 MB',
    sizeBytes: 202218996,
    sha256: '3ecc55306a95635c51f7403cc8e7b449bfb90dd9fc37b7af2c01ea1a43fe5cbd',
    requirement: 'Windows 10 / 11 · 64-bit · .exe installer',
    cta: 'Download for Windows',
  },
  macX64: {
    os: 'mac',
    file: 'AcadEng-1.0.0-x64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MACX64_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/v1.0.0-beta.2/AcadEng-1.0.0-x64.dmg',
    size: '216 MB',
    sizeBytes: 226402843,
    sha256: '841288ec201103a0ae7ac9f3aaa761dcb131e30640d8d27409d92b26e4fc3133',
    requirement: 'Intel Mac · macOS 12 or later · .dmg',
    cta: 'Download for Intel Mac',
  },
};
