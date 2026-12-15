# SaaS control plane (web + /api/v1). The local EXECUTION daemon (../server,
# which runs your claude/codex/opencode CLIs against the repo) intentionally
# stays on the faculty workstation — see docker-compose.yml notes.
FROM node:22-alpine AS deps
RUN apk add --no-cache openssl
WORKDIR /app
COPY package.json package-lock.json ./
COPY prisma ./prisma
RUN cp prisma/schema.postgres.prisma prisma/schema.prisma \
 && npm ci --no-audit --no-fund

FROM node:22-alpine AS builder
RUN apk add --no-cache openssl
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN cp prisma/schema.postgres.prisma prisma/schema.prisma
ENV DATABASE_URL=postgresql://build:build@localhost:5432/build
RUN npx prisma generate && npm run build

FROM node:22-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
RUN apk add --no-cache openssl
COPY --from=builder /app/package.json ./package.json
COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/prisma ./prisma
COPY --from=builder /app/scripts ./scripts
COPY --from=builder /app/lib/server/auth-core.mjs ./lib/server/auth-core.mjs
COPY --from=builder /app/docker-entrypoint.sh ./docker-entrypoint.sh
RUN chmod +x docker-entrypoint.sh && mkdir -p /data
EXPOSE 4310
ENTRYPOINT ["./docker-entrypoint.sh"]
