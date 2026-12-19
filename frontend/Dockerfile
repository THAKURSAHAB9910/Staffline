FROM node:20-alpine

WORKDIR /app

RUN addgroup -S staffline && adduser -S staffline -G staffline

COPY package.json package-lock.json* ./
RUN npm ci || npm install

COPY --chown=staffline:staffline . .

RUN mkdir -p /app/.next && chown -R staffline:staffline /app

USER staffline

EXPOSE 3000

CMD ["npm", "run", "dev"]
