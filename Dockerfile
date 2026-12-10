FROM node:22-bookworm-slim AS build
WORKDIR /app
ARG VITE_VIEWING_URL=/api/viewing
ENV VITE_VIEWING_URL=$VITE_VIEWING_URL
COPY package.json ./
RUN npm install --no-package-lock
COPY . .
RUN npm run build

FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=build /app/dist ./dist
COPY --from=build /app/src ./src
COPY --from=build /app/scripts ./scripts
ENV DATA_DIR=/app/data PORT=8080
EXPOSE 8080
CMD ["node", "--experimental-strip-types", "scripts/server.mjs"]
