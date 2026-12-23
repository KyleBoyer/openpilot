#!/usr/bin/env bash

export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export VECLIB_MAXIMUM_THREADS=1

# Older updaters source this file before handing control to the new launcher.
# Never ask one to stage the H7 device OS on an original comma three.
TICI_PORT_PENDING=0
if [ -f /AGNOS ]; then
  case "$(tr -d '\000' < /sys/firmware/devicetree/base/model)" in
    "comma tizi"|"comma mici") ;;
    *)
      TICI_PORT_PENDING=1
      export AGNOS_VERSION="$(< /VERSION)"
      ;;
  esac
fi

if [ "$TICI_PORT_PENDING" = 0 ] && [ -z "$AGNOS_VERSION" ]; then
  export AGNOS_VERSION="20.8-sunnypilot.1"
fi

export STAGING_ROOT="/data/safe_staging"
