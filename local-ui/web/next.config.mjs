import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

/** @type {import('next').NextConfig} */
const nextConfig = {
  // lib/server modules import local-ui/shared/* (course entitlements);
  // Turbopack refuses files outside the project root by default.
  // Desktop Webpack packaging expects server.js directly inside standalone.
  ...(process.env.ACADENG_DESKTOP_BUILD !== '1' ? { turbopack: { root: path.resolve(__dirname, '..') } } : {}),
  // Installers are served by GitHub Releases. Never bundle local builds into a server function.
  outputFileTracingExcludes: { '/*': ['../desktop/dist/**/*', '../desktop/resources/**/*'] },
  reactStrictMode: true,
  // A signed Electron bundle must remain read-only after launch.
  ...(process.env.ACADENG_DESKTOP_BUILD === '1' ? { experimental: { isrFlushToDisk: false } } : {}),
  // Prisma's generated client must stay a real external package at runtime.
  // Without this, Turbopack emits a hashed alias (@prisma/client-<hash>) as
  // an absolute symlink into the build machine's .next/standalone dir —
  // which dangles on any other machine and 500s every /api/v1 route.
  serverExternalPackages: ['@prisma/client'],
  // The daemon in ../server owns all repository/execution access; this app
  // is the SaaS control plane + polished shell proxying /api/* to it.
  // Standalone output only when NEXT_STANDALONE=1 (Docker image).
  ...(process.env.NEXT_STANDALONE === '1' ? { output: 'standalone' } : {}),
};
export default nextConfig;
