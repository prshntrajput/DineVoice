# Build it inside web/:  docker build -t dinevoice-web .

FROM node:22-trixie-slim AS packages
WORKDIR /code
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci


FROM node:22-trixie-slim AS build
WORKDIR /code
COPY --from=packages /code/node_modules node_modules
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1 FOR_DOCKER=1
RUN npm run build


FROM node:22-trixie-slim
WORKDIR /code
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
# "standalone" holds only the files that the server needs, and not all of node_modules.
COPY --from=build /code/.next/standalone ./
COPY --from=build /code/.next/static .next/static
USER node
CMD ["node", "server.js"]
