#!/usr/bin/env bash
set -euo pipefail

# Deploy and run a DFRobot_LcdDisplay example, custom .ino, or full hybrid App directory
# on Arduino UNO Q over SSH.
#
# Usage:
#   ./deploy.sh <example-name|path/to/sketch.ino|path/to/app-dir> [app-name]
#   ./deploy.sh list
#   ./deploy.sh ps
#   ./deploy.sh logs [app-name]
#   ./deploy.sh stop [app-name]
#
# Examples:
#   ./deploy.sh background
#   ./deploy.sh station lcd-cli-demo
#   ./deploy.sh lcd-python-dashboard
#   UNOQ_HOST=arduino@playai.local ./deploy.sh font

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB_SRC_DIR="${SCRIPT_DIR}/DFRobot_LcdDisplay/src"
EXAMPLES_DIR="${SCRIPT_DIR}/DFRobot_LcdDisplay/examples"

UNOQ_HOST="${UNOQ_HOST:-arduino@192.168.86.209}"
DEFAULT_APP="${UNOQ_APP:-lcd-demo}"

# Reuse one SSH connection so password auth only prompts once per run
SSH_OPTS=(
  -o ControlMaster=auto
  -o ControlPath=/tmp/unoq-ssh-%r@%h:%p
  -o ControlPersist=60
  -o ConnectTimeout=8
)

usage() {
  cat <<EOF
Usage:
  $0 <example-name|path/to/sketch.ino|path/to/app-dir> [app-name]
  $0 list
  $0 ps
  $0 logs [app-name]
  $0 stop [app-name]

Available examples:
$(ls -1 "${EXAMPLES_DIR}" | sed 's/^/  - /')

Environment overrides:
  UNOQ_HOST (default: ${UNOQ_HOST}, or e.g. arduino@playai.local)
  UNOQ_APP  (default: ${DEFAULT_APP})
EOF
}

if [[ $# -lt 1 ]]; then
  usage
  exit 1
fi

case "$1" in
  -h|--help)
    usage
    exit 0
    ;;
  list)
    ssh "${SSH_OPTS[@]}" "${UNOQ_HOST}" "arduino-app-cli app list"
    exit 0
    ;;
  ps)
    ssh "${SSH_OPTS[@]}" "${UNOQ_HOST}" "arduino-app-cli app ps"
    exit 0
    ;;
  logs)
    APP_NAME="${2:-${DEFAULT_APP}}"
    ssh "${SSH_OPTS[@]}" "${UNOQ_HOST}" "arduino-app-cli app logs user:${APP_NAME}"
    exit 0
    ;;
  stop)
    APP_NAME="${2:-${DEFAULT_APP}}"
    ssh "${SSH_OPTS[@]}" "${UNOQ_HOST}" "arduino-app-cli app stop user:${APP_NAME}"
    exit 0
    ;;
esac

TARGET="$1"
IS_FULL_APP=false
APP_DIR=""
SKETCH_FILE=""

if [[ -d "${TARGET}" && -f "${TARGET}/sketch/sketch.ino" ]]; then
  IS_FULL_APP=true
  APP_DIR="$(cd "${TARGET}" && pwd)"
  APP_NAME="${2:-$(basename "${APP_DIR}")}"
  SKETCH_FILE="${APP_DIR}/sketch/sketch.ino"
elif [[ -d "${SCRIPT_DIR}/${TARGET}" && -f "${SCRIPT_DIR}/${TARGET}/sketch/sketch.ino" ]]; then
  IS_FULL_APP=true
  APP_DIR="$(cd "${SCRIPT_DIR}/${TARGET}" && pwd)"
  APP_NAME="${2:-$(basename "${APP_DIR}")}"
  SKETCH_FILE="${APP_DIR}/sketch/sketch.ino"
elif [[ -f "${TARGET}" ]]; then
  APP_NAME="${2:-${DEFAULT_APP}}"
  SKETCH_FILE="${TARGET}"
elif [[ -f "${EXAMPLES_DIR}/${TARGET}/${TARGET}.ino" ]]; then
  APP_NAME="${2:-${DEFAULT_APP}}"
  SKETCH_FILE="${EXAMPLES_DIR}/${TARGET}/${TARGET}.ino"
else
  echo "Error: Could not find app dir, sketch '${TARGET}', or example '${EXAMPLES_DIR}/${TARGET}/${TARGET}.ino'" >&2
  echo "" >&2
  usage >&2
  exit 1
fi

REMOTE_APP_DIR="\$HOME/ArduinoApps/${APP_NAME}"

echo "==> Target board : ${UNOQ_HOST}"
echo "==> App name     : ${APP_NAME}"
echo "==> Sketch       : ${SKETCH_FILE}"
if [[ "${IS_FULL_APP}" == "true" ]]; then
  echo "==> Hybrid app   : ${APP_DIR}"
fi

# 1. Stop any running apps so MCU/I2C/RouterBridge are free, and ensure target app exists
ssh "${SSH_OPTS[@]}" "${UNOQ_HOST}" "
  if [ ! -d \"${REMOTE_APP_DIR}\" ]; then
    echo 'Creating app ${APP_NAME}...'
    arduino-app-cli app new '${APP_NAME}'
  fi
  mkdir -p \"${REMOTE_APP_DIR}/sketch\" \"${REMOTE_APP_DIR}/python\"
"

# 2. Copy library source files and sketch (plus app.yaml / python/ for full hybrid apps)
echo "==> Copying library & sketch to ${UNOQ_HOST}:~/ArduinoApps/${APP_NAME}/sketch/..."
scp "${SSH_OPTS[@]}" \
  "${LIB_SRC_DIR}/DFRobot_LcdDisplay.h" \
  "${LIB_SRC_DIR}/DFRobot_LcdDisplay.cpp" \
  "${UNOQ_HOST}:~/ArduinoApps/${APP_NAME}/sketch/"

scp "${SSH_OPTS[@]}" \
  "${SKETCH_FILE}" \
  "${UNOQ_HOST}:~/ArduinoApps/${APP_NAME}/sketch/sketch.ino"

if [[ "${IS_FULL_APP}" == "true" ]]; then
  if [[ -f "${APP_DIR}/app.yaml" ]]; then
    scp "${SSH_OPTS[@]}" "${APP_DIR}/app.yaml" "${UNOQ_HOST}:~/ArduinoApps/${APP_NAME}/app.yaml"
  fi
  if [[ -f "${APP_DIR}/sketch/sketch.yaml" ]]; then
    scp "${SSH_OPTS[@]}" "${APP_DIR}/sketch/sketch.yaml" "${UNOQ_HOST}:~/ArduinoApps/${APP_NAME}/sketch/sketch.yaml"
  fi
  if [[ -d "${APP_DIR}/python" ]]; then
    echo "==> Copying Python app files..."
    scp "${SSH_OPTS[@]}" -r "${APP_DIR}/python/." "${UNOQ_HOST}:~/ArduinoApps/${APP_NAME}/python/"
  fi
fi

# 3. Stop if already running, then compile, flash MCU, and start
echo "==> Building, flashing, and starting user:${APP_NAME}..."
ssh "${SSH_OPTS[@]}" "${UNOQ_HOST}" "
  arduino-app-cli app stop 'user:${APP_NAME}' >/dev/null 2>&1 || true
  arduino-app-cli app start 'user:${APP_NAME}'
"

echo "==> Done! View logs with: $0 logs ${APP_NAME}"
