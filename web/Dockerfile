# 빌드 컨텍스트: 저장소 루트 (docker-compose.yml 참고)
FROM node:22-bookworm-slim AS deps
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM deps AS build
COPY web/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-bookworm-slim AS run
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0 \
    MIGRATIONS_DIR=/app/db/migrations
WORKDIR /app/web
COPY --from=build /app/web/.next/standalone ./
COPY --from=build /app/web/.next/static ./.next/static
COPY --from=build /app/web/public ./public
COPY --from=build /app/web/scripts/migrate.mjs ./scripts/migrate.mjs
# 마이그레이션 스크립트가 쓰는 드라이버(standalone 번들에는 들어가지 않는다)
COPY --from=build /app/web/node_modules/postgres ./scripts/node_modules/postgres
COPY db/migrations /app/db/migrations
# worker 와 같은 UID 로 실행해 공유 파일 볼륨(/data/files)을 함께 쓴다.
RUN mkdir -p /data/files && chown 10001:10001 /data/files
USER 10001:10001
EXPOSE 3000
# 시작할 때 마이그레이션을 적용한 뒤 서버를 띄운다(이미 적용된 것은 건너뛴다).
CMD ["sh", "-c", "node scripts/migrate.mjs && exec node server.js"]
