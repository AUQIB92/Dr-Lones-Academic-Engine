/**
 * AcadEng Beta marketing homepage (/): release configuration.
 *
 * Download URLs default to the local `/downloads/[os]` route, which streams
 * the built installers from `desktop/dist/` when running from this repo.
 * For a public deploy, set these build-time env vars to your GitHub Release
 * (or CDN) URLs instead — no code change needed:
 *
 *   NEXT_PUBLIC_DOWNLOAD_MAC_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.8/AcadEng-1.0.0-arm64.dmg
 *   NEXT_PUBLIC_DOWNLOAD_WIN_URL=https://github.com/<owner>/<repo>/releases/download/desktop-v1.0.0-beta.8/AcadEng.Setup.1.0.0.exe
 *
 * Values below are synced (2026-12-20) to the public desktop-v1.0.0-beta.8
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
    sizeBytes: 187729518,
    sha256: '88651864c6568328e553c0ad95a3d27ebca56851cf18162f8e2c38ae2ece00ff',
    requirement: 'Apple Silicon · macOS 12 or later · .dmg',
    cta: 'Download for macOS',
  },
  win: {
    os: 'win',
    file: 'AcadEng Setup 1.0.0.exe',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_WIN_URL || '/downloads/win',
    size: '174 MB',
    sizeBytes: 182851478,
    sha256: 'f7259a2b6363a2e039f244fbe36a0432aa50754bd68940ec2675e86ef3bb7cd7',
    requirement: 'Windows 10 / 11 · 64-bit · .exe installer',
    cta: 'Download for Windows',
  },
  macX64: {
    os: 'mac',
    file: 'AcadEng-1.0.0-x64.dmg',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_MACX64_URL || '/downloads/mac-x64',
    size: '184 MB',
    sizeBytes: 192580198,
    sha256: '53c70653e194fb22d72127c433d10d8559ea08b37e45e9d2e0efbad4ae0806c1',
    requirement: 'Intel Mac · macOS 12 or later · .dmg',
    cta: 'Download for Intel Mac',
  },
  linux: {
    os: 'linux',
    file: 'AcadEng-1.0.0.AppImage',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_URL || '/downloads/linux',
    size: '190 MB',
    sizeBytes: 199741930,
    sha256: '53e8c661a83732d5ae317b2cde87ecc015f48f2eded8f2a27620078e93bdd5f8',
    requirement: 'Linux 64-bit · portable AppImage — no install, run it anywhere',
    cta: 'Download for Linux (.AppImage)',
  },
  linuxDeb: {
    os: 'linux',
    file: 'acadeng-desktop_1.0.0_amd64.deb',
    url: process.env.NEXT_PUBLIC_DOWNLOAD_LINUX_DEB_URL || 'https://github.com/AUQIB92/Dr-Lones-Academic-Engine/releases/download/desktop-v1.0.0-beta.8/acadeng-desktop_1.0.0_amd64.deb',
    size: '157 MB',
    sizeBytes: 164586848,
    sha256: 'a95043b89cd9142ffd18aabc0e32e720c5a44c2c37b3af618757fb1484d8350b',
    requirement: 'Linux 64-bit · Debian/Ubuntu package (.deb)',
    cta: 'Download .deb',
  },
};
