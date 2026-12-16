#!/bin/sh
# What the built obstore toolbox stage reports about itself, as uid 10001.
# Usage: sh capture.sh IMAGE > version.txt 2>&1
set -u
image=$1
run() { docker run --rm --user 10001:10001 "$image" "$@"; }
echo '$ /opt/obstore-venv/bin/python -I -c <versions>'
run /opt/obstore-venv/bin/python -I -c 'import obstore, obstore._obstore as o, sys; print("obstore", obstore.__version__); print("_object_store_version", o._object_store_version); print("_object_store_source", o._object_store_source); print("python", sys.version.split()[0])'
echo '$ /opt/obstore-venv/bin/python -m pip list --format=freeze --disable-pip-version-check --no-cache-dir'
run /opt/obstore-venv/bin/python -m pip list --format=freeze --disable-pip-version-check --no-cache-dir
echo '$ sha256sum /opt/obstore/obstore_list.py /tmp/obstore-wheels/*.whl  (as root: the fetched wheels are mode 0600)'
docker run --rm --user 0:0 "$image" sh -c 'sha256sum /opt/obstore/obstore_list.py /tmp/obstore-wheels/*.whl'
echo '$ /opt/obstore-venv/bin/python -I /opt/obstore/obstore_list.py --help'
run /opt/obstore-venv/bin/python -I /opt/obstore/obstore_list.py --help
