#!/usr/bin/env bash
set -euo pipefail

PROJECT="${PROJECT:-INC-SRv6}"
COS_USER="${COS_USER:-rzy}"
SLOTS="${SLOTS:-20}"
GIT_COMMIT="$(git rev-parse HEAD)"
GIT_SHORT="$(git rev-parse --short=8 HEAD)"
GIT_BRANCH="${GITHUB_REF_NAME:-$(git rev-parse --abbrev-ref HEAD)}"
GIT_REPO="${GITHUB_REPOSITORY:-unicorners-compin/${PROJECT}}"
RUN_ID="${RUN_ID:-$(date -u +%Y%m%dT%H%M%SZ)-${GIT_SHORT}}"
SIM_CMD="${SIM_CMD:?SIM_CMD is required}"
RESULT_DIR="${RESULT_DIR:?RESULT_DIR is required}"

# 1. Queue and execute simulation in node09 44-core ts pool (unless SKIP_SIM=1)
if [ "${SKIP_SIM:-0}" != "1" ]; then
  echo "=== Submitting to node09 ts pool (SLOTS=${SLOTS}, RUN_ID=${RUN_ID}) ==="
  /home/rzy/research/bin/node09-ts-run "${SLOTS}" bash -lc "${SIM_CMD}"
fi

# 2. Compress simulation results directory
STAGE_DIR="$(mktemp -d /tmp/cos-stage-${RUN_ID}.XXXXXX)"
ARCHIVE_NAME="${RUN_ID}.tar.gz"
ARCHIVE_PATH="${STAGE_DIR}/${ARCHIVE_NAME}"
tar -czf "${ARCHIVE_PATH}" -C "$(dirname "${RESULT_DIR}")" "$(basename "${RESULT_DIR}")"

# 3. Generate manifest.json
COS_PREFIX="users/${COS_USER}/simulation-results/${PROJECT}/${RUN_ID}"
MANIFEST_PATH="${STAGE_DIR}/manifest.json"

python3 - <<PY
import hashlib, json, os, datetime

archive_path = "${ARCHIVE_PATH}"
archive_name = "${ARCHIVE_NAME}"
cos_prefix = "${COS_PREFIX}"

h = hashlib.sha256()
with open(archive_path, "rb") as f:
    for chunk in iter(lambda: f.read(1024 * 1024), b""):
        h.update(chunk)
sha256_hex = h.hexdigest()
size_bytes = os.path.getsize(archive_path)

manifest = {
    "schema_version": "1.0",
    "project": "${PROJECT}",
    "run_id": "${RUN_ID}",
    "created_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "host": os.uname().nodename,
    "user": "${COS_USER}",
    "ts_slots": int("${SLOTS}"),
    "command": """${SIM_CMD}""",
    "git": {
        "repository": "${GIT_REPO}",
        "branch": "${GIT_BRANCH}",
        "commit_sha": "${GIT_COMMIT}",
    },
    "cos": {
        "bucket": "compin-team-docs-1326842184",
        "region": "ap-chengdu",
        "prefix": cos_prefix + "/",
    },
    "files": [
        {
            "relative_path": archive_name,
            "cos_key": f"{cos_prefix}/{archive_name}",
            "size_bytes": size_bytes,
            "sha256": sha256_hex,
        }
    ],
}

with open("${MANIFEST_PATH}", "w", encoding="utf-8") as out:
    json.dump(manifest, out, indent=2, ensure_ascii=False)
print(json.dumps(manifest, indent=2, ensure_ascii=False))
PY

# 4. Upload archive + manifest.json via compin-cos-direct to Tencent Cloud COS
COS_BIN="/home/rzy/research/bin/compin-cos-direct"
if [ ! -x "${COS_BIN}" ] && [ -x "/usr/local/bin/compin-cos-direct" ]; then
  COS_BIN="/usr/local/bin/compin-cos-direct"
fi

echo "Uploading via ${COS_BIN}..."
"${COS_BIN}" put "${ARCHIVE_PATH}" "${COS_PREFIX}/${ARCHIVE_NAME}"
"${COS_BIN}" put "${MANIFEST_PATH}" "${COS_PREFIX}/manifest.json"
"${COS_BIN}" head "${COS_PREFIX}/manifest.json"
"${COS_BIN}" get "${STAGE_DIR}/readback-manifest.json" "${COS_PREFIX}/manifest.json"
sha256sum "${MANIFEST_PATH}" "${STAGE_DIR}/readback-manifest.json"

# 5. Retain local manifest receipt
mkdir -p "/home/rzy/research/cos-manifests/${PROJECT}"
cp -f "${MANIFEST_PATH}" "/home/rzy/research/cos-manifests/${PROJECT}/${RUN_ID}-manifest.json"
cp -f "${MANIFEST_PATH}" "${RESULT_DIR}/manifest.json"
rm -rf "${STAGE_DIR}"
