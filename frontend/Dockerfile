FROM node:20-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .

ARG VITE_API_BASE_URL=/api
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

RUN npm run build

FROM nginx:1.27-alpine AS runtime

ENV PORT=80

COPY --from=build /app/dist /usr/share/nginx/html
COPY docker-entrypoint.d/40-configure-runtime.sh /docker-entrypoint.d/40-configure-runtime.sh

RUN sed -i 's/\r$//' /docker-entrypoint.d/40-configure-runtime.sh \
    && chmod +x /docker-entrypoint.d/40-configure-runtime.sh

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null "http://127.0.0.1:${PORT:-80}/healthz" || exit 1

CMD ["nginx", "-g", "daemon off;"]
