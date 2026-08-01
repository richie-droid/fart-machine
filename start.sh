#!/bin/sh
set -e

DATA_ROOT="${RAILWAY_VOLUME_MOUNT_PATH:-/data}"

if [ ! -d "$DATA_ROOT/database" ]; then
  mkdir -p "$DATA_ROOT/database"
  cp -r 02_system/database/. "$DATA_ROOT/database/"
fi

if [ ! -d "$DATA_ROOT/rosters" ]; then
  mkdir -p "$DATA_ROOT/rosters"
  cp -r 01_input/rosters/. "$DATA_ROOT/rosters/"
fi

rm -rf 02_system/database
ln -s "$DATA_ROOT/database" 02_system/database

rm -rf 01_input/rosters
ln -s "$DATA_ROOT/rosters" 01_input/rosters

exec streamlit run app.py --server.port="$PORT" --server.address=0.0.0.0
