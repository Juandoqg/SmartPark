FROM node:24-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./

RUN npm ci

COPY . .

# vite.config.js sets base "/app/", so the bundle is served under /app/.
RUN npm run build

FROM nginx:alpine

COPY --from=build /app/dist /usr/share/nginx/html/app

EXPOSE 80
