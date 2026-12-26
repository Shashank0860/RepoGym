#!/bin/sh
set -eu
mkdir -p /app/data/repositories
chown repogym:repogym /app/data /app/data/repositories
exec gosu repogym "$@"
