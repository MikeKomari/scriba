#!/bin/sh
# Create .env from .env.example with a random API token and admin password. Never overwrites.
set -eu
[ -f .env ] && { echo ".env exists; leaving it as is."; exit 0; }
rand() { head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
token=$(rand)
password=$(rand | cut -c1-16)
umask 077
awk -v t="$token" -v p="$password" '
  /^API_TOKEN=/      { print "API_TOKEN=" t; next }
  /^ADMIN_PASSWORD=/ { print "ADMIN_PASSWORD=" p; next }
  { print }
' .env.example > .env
echo "Created .env. Web UI password: $password"
echo "(It is ADMIN_PASSWORD in .env. Add MODEL_API_KEY there to turn the model on.)"
