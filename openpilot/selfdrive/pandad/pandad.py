#!/usr/bin/env python3
# simple pandad wrapper that updates the panda first
import os
import usb1
import time
import signal
import subprocess
from pathlib import Path

from panda import Panda, PandaDFU, PandaProtocolMismatch, McuType, FW_PATH
from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.common.hardware import HARDWARE
from openpilot.common.swaglog import cloudlog

from openpilot.sunnypilot.selfdrive.pandad.rivian_long_flasher import flash_rivian_long


TICI_USB_SERIAL = Path("/sys/bus/usb/devices/1-1.2/serial")


def tici_serial(timeout: float = 15.) -> str:
  # AGNOS 20.8.3 grants access via uevent_helper.sh after the reset GPIO toggles.
  deadline = time.monotonic() + timeout
  while True:
    try:
      serial = TICI_USB_SERIAL.read_text().strip()
      if len(serial) == 24 and Panda.usb_list().count(serial) == 1:
        return serial
    except OSError:
      pass
    if time.monotonic() >= deadline:
      raise TimeoutError("Internal DOS Panda did not enumerate on USB")
    time.sleep(0.1)


def get_expected_signature(mcu: McuType = McuType.H7) -> bytes:
  fn = os.path.join(FW_PATH, mcu.config.app_fn)
  return Panda.get_signature_from_firmware(fn)

def prepare_dos(serial: str) -> None:
  # Only program the application through a recognized bootstub. Never
  # replace a bootloader or recover an arbitrary USB DFU device on TICI.
  with Panda(serial, usb_only=True, disable_checks=False, configure_can=False) as panda:
    if panda.get_type() != Panda.HW_TYPE_DOS or panda.get_mcu_type() != McuType.F4:
      raise RuntimeError("Expected internal DOS Panda on TICI")
    expected = get_expected_signature(McuType.F4)
    if panda.bootstub or panda.get_signature() != expected:
      if os.getenv("TICI_PANDA_FLASH") != "1":
        raise RuntimeError("DOS firmware mismatch. Explicit bench update required")
      panda.flash()
    if panda.bootstub or panda.get_type() != Panda.HW_TYPE_DOS or panda.get_signature() != expected:
      raise RuntimeError("DOS Panda failed firmware verification")
    if panda.can_version != Panda.CAN_PACKET_VERSION:
      raise RuntimeError("DOS Panda CAN packet version mismatch")
    panda.health()  # also checks the health packet version


def flash_panda(panda_serial: str):
  if HARDWARE.get_device_type() == "tici":
    if panda_serial != tici_serial():
      raise RuntimeError("Refusing to flash an external Panda")
    return prepare_dos(panda_serial)
  panda = Panda(panda_serial)

  # skip flashing if the detected panda is not supported
  if panda.get_type() not in Panda.H7_DEVICES:
    cloudlog.warning(f"Panda {panda_serial} is not supported (hw_type: {panda.get_type()}), skipping flash...")
    panda.close()
    return

  fw_signature = get_expected_signature()
  internal_panda = panda.is_internal()

  panda_version = "bootstub" if panda.bootstub else panda.get_version()
  panda_signature = b"" if panda.bootstub else panda.get_signature()
  cloudlog.warning(f"Panda {panda_serial} connected, version: {panda_version}, signature {panda_signature.hex()[:16]}, expected {fw_signature.hex()[:16]}")

  if panda.bootstub or panda_signature != fw_signature:
    cloudlog.info("Panda firmware out of date, update required")
    panda.flash()
    cloudlog.info("Done flashing")

  if panda.bootstub:
    bootstub_version = panda.get_version()
    cloudlog.info(f"Flashed firmware not booting, flashing development bootloader. {bootstub_version=}, {internal_panda=}")
    if internal_panda:
      HARDWARE.recover_internal_panda()
    panda.recover(reset=(not internal_panda))
    cloudlog.info("Done flashing bootstub")

  if panda.bootstub:
    cloudlog.info("Panda still not booting, exiting")
    raise AssertionError

  panda_signature = panda.get_signature()
  if panda_signature != fw_signature:
    cloudlog.info("Version mismatch after flashing, exiting")
    raise AssertionError

  panda.close()


def check_panda_support(panda_serials: list[str]) -> list[str]:
  if HARDWARE.get_device_type() == "tici":
    serial = tici_serial()
    return [serial] if serial in panda_serials else []
  spi_serials = set(Panda.spi_list())
  for serial in panda_serials:
    if serial in spi_serials:
      return [serial]

  for serial in panda_serials:
    panda = Panda(serial)
    is_internal = panda.is_internal() and panda.get_type() in Panda.H7_DEVICES
    panda.close()
    if is_internal:
      return [serial]

  return []


def main() -> None:
  tici = HARDWARE.get_device_type() == "tici"

  # signal pandad to close the relay and exit
  def signal_handler(signum, frame):
    cloudlog.info(f"Caught signal {signum}, exiting")
    nonlocal do_exit
    do_exit = True
    if process is not None:
      process.send_signal(signal.SIGINT)

  process = None
  do_exit = False
  signal.signal(signal.SIGINT, signal_handler)

  # check health for lost heartbeat
  try:
    for s in ([tici_serial(timeout=0)] if tici else Panda.list()):
      with Panda(s, usb_only=tici, disable_checks=not tici, configure_can=not tici) as p:
        health = p.health()
        if p.is_internal() and health["heartbeat_lost"]:
          Params().put_bool("PandaHeartbeatLost", True, block=True)
          cloudlog.event("heartbeat lost", deviceState=health)
  except Exception:
    cloudlog.exception("pandad.uncaught_exception")

  count = 0
  while not do_exit:
    try:
      cloudlog.event("pandad.flash_and_connect", count=count)
      if tici or (count % 2) == 0:
        HARDWARE.reset_internal_panda()
      else:
        HARDWARE.recover_internal_panda()
      count += 1

      if tici:
        serial = tici_serial()
        prepare_dos(serial)
        args = ["./pandad", serial]
      else:
        for serial in PandaDFU.list():
          cloudlog.info(f"Panda in DFU mode found, flashing recovery {serial}")
          PandaDFU(serial).recover()
          time.sleep(1)

        panda_serials = Panda.list()
        if not panda_serials:
          continue
        flash_rivian_long(panda_serials)
        panda_serials = check_panda_support(panda_serials)
        assert len(panda_serials) == 1
        flash_panda(panda_serials[0])
        args = ["./pandad"]

      if not do_exit:
        os.environ['MANAGER_DAEMON'] = 'pandad'
        process = subprocess.Popen(args, cwd=os.path.join(BASEDIR, "openpilot/selfdrive/pandad"))
        process.wait()
    # TODO: wrap all panda exceptions in a base panda exception
    except RuntimeError:
      if tici:
        # A firmware or board mismatch requires intervention, not a reset loop.
        raise
      cloudlog.exception("pandad.uncaught_exception")
    except usb1.USBError:
      # a panda was disconnected while setting everything up. let's try again
      cloudlog.exception("Panda USB exception while setting up")
    except PandaProtocolMismatch:
      cloudlog.exception("pandad.protocol_mismatch")
    except Exception:
      cloudlog.exception("pandad.uncaught_exception")


if __name__ == "__main__":
  main()
