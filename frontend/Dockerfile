FROM node:20-alpine

# Install system dependencies including timezone data
RUN apk add --no-cache tzdata

WORKDIR /app

# Install dependencies reproducibly from package-lock.json with network retry resilience
COPY package*.json ./
RUN npm ci --fetch-retries=5 --fetch-retry-mintimeout=2000 --fetch-retry-maxtimeout=15000

# Copy application files
COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
