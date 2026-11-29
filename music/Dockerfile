# Site music.chapote.fr : bundle statique servi par nginx, qui relaie aussi
# /api/music/ vers le service `api` du compose (même origine, pas de CORS).
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json ./
RUN npm install --no-audit --no-fund
COPY . .
# Version affichée en bas de page : tag du déploiement (deploy.sh), « dev » sinon.
ARG VITE_APP_VERSION=dev
ENV VITE_APP_VERSION=$VITE_APP_VERSION
RUN npm run build

FROM nginx:1.27-alpine
# modèle : ${MUSIC_PROXY_KEY} remplacé au démarrage (entrypoint de l'image nginx)
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
