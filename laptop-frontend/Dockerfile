FROM node:22.12.0-alpine@sha256:51eff88af6dff26f59316b6e356188ffa2c422bd3c3b76f2556a2e7e89d080bd
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Vite writes its cache and a temporary copy of its config next to the app.
RUN chown -R node:node /app
USER node
EXPOSE 8012
CMD ["npx", "vite"]
