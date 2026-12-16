#!/usr/bin/env bash
# usage: faultprobe.sh <outdir>; runs each fault against both capsule images.
set -uo pipefail
OUT=$1; mkdir -p "$OUT"
S=$(cd "$(dirname "$0")" && pwd)
port=18500
: > "$OUT/summary.txt"
for fault in 500 429 truncate; do
  for ver in 2.36.1 2.44.1; do
    port=$((port+1))
    log="$OUT/requests.$fault.$ver.log"; : > "$log"
    python3 -I "$S/faultserver.py" "$port" "$fault" "$log" & srv=$!
    sleep 0.5
    argv=(/usr/local/bin/aws s3api list-objects-v2 --bucket probe --region us-east-1
          --no-sign-request --endpoint-url "http://127.0.0.1:$port"
          --query 'Contents[].[Key,Size,ETag,LastModified,StorageClass]' --output text)
    start=$(date +%s.%N)
    docker run --rm --network host --cap-drop ALL --security-opt no-new-privileges:true \
      -e AWS_EC2_METADATA_DISABLED=true -e TZ=UTC -e HOME=/nonexistent \
      -e AWS_SHARED_CREDENTIALS_FILE=/nonexistent -e AWS_CONFIG_FILE=/nonexistent \
      "s3ls-awscli-capsule:$ver" "${argv[@]}" --debug \
      > "$OUT/stdout.$fault.$ver.txt" 2> "$OUT/debug.$fault.$ver.txt"
    rc=$?
    end=$(date +%s.%N)
    kill $srv; wait $srv 2>/dev/null
    n=$(wc -l < "$log")
    gaps=$(awk 'NR>1{printf "%.3f ", $1-p} {p=$1}' "$log")
    sdk=$(grep -o "'amz-sdk-request': b'[^']*'" "$OUT/debug.$fault.$ver.txt" | sed "s/.*b'//; s/'$//" | tr '\n' ' ')
    rows=$(grep -c '' "$OUT/stdout.$fault.$ver.txt")
    line="fault=$fault version=$ver exit=$rc requests=$n inter_request_gaps_s=[${gaps% }] amz_sdk_request=[${sdk% }] stdout_lines=$rows wall_s=$(python3 -I -c "print(f'{$end-$start:.1f}')")"
    echo "$line" | tee -a "$OUT/summary.txt"
    echo "  argv: ${argv[*]} --debug" >> "$OUT/summary.txt"
  done
done
