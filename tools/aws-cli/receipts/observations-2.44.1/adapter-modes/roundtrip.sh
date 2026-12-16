#!/usr/bin/env bash
# Round-trip every adapter mode on one capsule image over one public prefix.
# usage: roundtrip.sh <repo> <image-tag> <outdir>
set -uo pipefail
REPO=$1; IMAGE=$2; OUT=$3
BUCKET=noaa-normals-pds; REGION=us-east-1; PREFIX=normals-hourly/
mkdir -p "$OUT"
cd "$REPO"
MODES="s3api-v2-text s3api-v2-json s3api-v2-yamlstream s3api-v1-text s3api-versions-text s3api-v2-delimiter s3api-v2-remainder s3-ls-recursive s3-ls-delimiter"
: > "$OUT/payload.hashes"
for mode in $MODES; do
  argv_json=$(uv run --quiet python tools/aws-cli/adapter/command.py "$mode" "$BUCKET" "$REGION" "$PREFIX")
  mapfile -t argv < <(python3 -I -c 'import json,sys; [print(a) for a in json.loads(sys.argv[1])]' "$argv_json")
  start=$(date +%s.%N)
  docker run --rm --cap-drop ALL --security-opt no-new-privileges:true \
    -e AWS_EC2_METADATA_DISABLED=true -e TZ=UTC -e HOME=/nonexistent \
    -e AWS_ACCESS_KEY_ID= -e AWS_SECRET_ACCESS_KEY= -e AWS_SESSION_TOKEN= \
    -e AWS_SHARED_CREDENTIALS_FILE=/nonexistent -e AWS_CONFIG_FILE=/nonexistent \
    "$IMAGE" "${argv[@]}" > "$OUT/raw.$mode" 2> "$OUT/stderr.$mode.txt"
  rc=$?
  end=$(date +%s.%N)
  wall=$(python3 -I -c "print(f'{$end-$start:.1f}')")
  uv run --quiet python tools/aws-cli/adapter/normalize.py "$mode" "$PREFIX" --input "$OUT/raw.$mode" > "$OUT/norm.$mode" 2> "$OUT/normerr.$mode"
  nrc=$?
  rows=$(wc -l < "$OUT/norm.$mode")
  keys=$(cut -f1 "$OUT/norm.$mode" | LC_ALL=C sort -u)
  distinct=$(printf '%s' "$keys" | grep -c '' )
  keyset=$(printf '%s\n' "$keys" | sha256sum | cut -d' ' -f1)
  [ -z "$keys" ] && keyset=$(printf '' | sha256sum | cut -d' ' -f1)
  {
    echo "[$mode]"
    echo "argv=$argv_json"
    echo "exit=$rc"
    echo "normalizer_exit=$nrc"
    echo "wall_s=$wall"
    echo "raw_bytes=$(wc -c < "$OUT/raw.$mode")"
    echo "raw_sha256=$(sha256sum < "$OUT/raw.$mode" | cut -d' ' -f1)"
    echo "stderr_bytes=$(wc -c < "$OUT/stderr.$mode.txt")"
    echo "normalized_rows=$rows"
    echo "distinct_keys=$distinct"
    echo "keyset_sha256=$keyset"
    echo "normalized_sha256=$(sha256sum < "$OUT/norm.$mode" | cut -d' ' -f1)"
    echo
  } >> "$OUT/payload.hashes"
  echo "$mode rc=$rc nrc=$nrc rows=$rows distinct=$distinct wall=$wall"
done
