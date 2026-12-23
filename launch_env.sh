#!/usr/bin/env bash

export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export VECLIB_MAXIMUM_THREADS=1

# Legacy updaters probe AGNOS_VERSION using their own single-manifest loader.
# Defer a C3 migration to this tree's hardware-aware launcher.
TICI_DEVICE=0
TICI_AGNOS_VERSION=20.8.3
if [ -f /AGNOS ]; then
  case "$(tr -d '\000' < /sys/firmware/devicetree/base/model)" in
    "comma tici")
      TICI_DEVICE=1
      export AGNOS_VERSION="$(< /VERSION)"
      ;;
    "comma tizi"|"comma mici") ;;
    *)
      TICI_DEVICE=unknown
      export AGNOS_VERSION="$(< /VERSION)"
      ;;
  esac
fi

if [ "$TICI_DEVICE" = 0 ] && [ -z "$AGNOS_VERSION" ]; then
  export AGNOS_VERSION="20.8-sunnypilot.1"
fi

export STAGING_ROOT="/data/safe_staging"
