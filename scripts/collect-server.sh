#!/bin/sh
set -eu
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
data_dir=${DATA_DIR:-"$script_dir/../data"}
mkdir -p "$data_dir"
DATA_DIR="$data_dir" exec python3 "$script_dir/collect_server.py"
