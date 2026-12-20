export function AppleIcon({ size = 19 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M16.37 12.62c.02 2.5 2.19 3.33 2.21 3.34-.02.06-.35 1.19-1.15 2.36-.7 1.02-1.42 2.04-2.56 2.06-1.12.02-1.48-.66-2.76-.66-1.28 0-1.68.64-2.74.68-1.1.04-1.94-1.1-2.64-2.12-1.44-2.08-2.54-5.88-1.06-8.45.73-1.28 2.04-2.09 3.46-2.11 1.08-.02 2.1.73 2.76.73.66 0 1.9-.9 3.2-.77.54.02 2.07.22 3.05 1.65-.08.05-1.82 1.06-1.8 3.17M14.5 5.52c.59-.72.99-1.71.88-2.7-.85.03-1.88.57-2.5 1.28-.55.63-1.03 1.65-.9 2.62.95.07 1.92-.48 2.52-1.2" />
    </svg>
  );
}

export function LinuxIcon({ size = 19 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="m4 17 6-5-6-5" />
      <path d="M12 19h8" />
    </svg>
  );
}

export function WindowsIcon({ size = 19 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M3 5.6 10.6 4.5v7.1H3V5.6Zm8.6-1.24L21 3v8.6h-9.4V4.36ZM3 12.6h7.6v7.1L3 18.6v-6Zm8.6 0H21V21l-9.4-1.3v-7.1Z" />
    </svg>
  );
}
