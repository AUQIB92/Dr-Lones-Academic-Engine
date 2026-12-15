# Execution-plane daemon sidecar for the compose stack.
# Serves the Studio APIs (courses, artifacts, jobs, compile) against the
# mounted repository at REPO_ROOT.
#
# The major agent CLIs are baked in (Linux builds) so the Dashboard detects
# them inside the container stack:
#   - opencode        (pinned v2.5.1 release binary — matches the host brew
#                      opencode-v2 DB schema for the auth snapshot mount)
#   - claude          (npm @anthropic-ai/claude-code) — auth: ANTHROPIC_API_KEY
#   - codex           (npm @openai/codex)    — auth: OPENAI_API_KEY
# glibc (node:22-slim) is required: upstream CLI binaries link glibc, not musl.
# For subscription-auth generation with your workstation logins, run the
# host daemon instead (`npm start` in local-ui/) — see README.
FROM node:22-slim
ARG OPENCODE_VERSION=v2.5.1
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 curl ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g --no-audit --no-fund @anthropic-ai/claude-code @openai/codex \
 && ARCH="$(uname -m | sed -e 's/^aarch64$/arm64/' -e 's/^x86_64$/x64/')" \
 && curl -fsSL "https://github.com/anomalyco/opencode/releases/download/${OPENCODE_VERSION}/opencode-linux-${ARCH}.tar.gz" -o /tmp/opencode.tar.gz \
 && tar -xzf /tmp/opencode.tar.gz -C /usr/local/bin opencode \
 && rm /tmp/opencode.tar.gz \
 && opencode --version
WORKDIR /app
COPY server ./server
# scripts/quality_score.py etc. come from the repo mount at /repo (REPO_ROOT)
ENV PORT=4311 \
    LOCAL_UI_IN_CONTAINER=1 \
    REPO_ROOT=/repo \
    LOCAL_UI_BIND=0.0.0.0 \
    LOCAL_UI_ALLOW_NETWORK=1 \
    LOCAL_UI_TOKEN_FILE=/shared/daemon.json
EXPOSE 4311
CMD ["node", "server/index.js"]
