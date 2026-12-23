import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from panda import McuType, Panda
from openpilot.common.hardware.comma import agnos
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.common.version import build_metadata_from_dict

from openpilot.common.basedir import BASEDIR
from openpilot.common.hardware import HARDWARE
from openpilot.selfdrive.pandad import pandad
from openpilot.system.updated import updated


class TestTiciPort(OpenpilotTestCase):
  @parameterized.expand([("tici", True), ("unknown", True), ("tizi", False), ("mici", False)], names=["device", "blocked"])
  def test_agnos_staging(self, device, blocked):
    tmp_path = Path(self.enterContext(tempfile.TemporaryDirectory()))
    # Exercise both legacy update probing and the launcher before any hardware side effects.
    (tmp_path / "AGNOS").touch()
    (tmp_path / "VERSION").write_text("12.8\n")
    (tmp_path / "model").write_bytes(f"comma {device}\0".encode())
    env = (Path(BASEDIR) / "launch_env.sh").read_text()
    env = env.replace("/AGNOS", str(tmp_path / "AGNOS")).replace("/VERSION", str(tmp_path / "VERSION"))
    (tmp_path / "launch_env.sh").write_text(env.replace("/sys/firmware/devicetree/base/model", str(tmp_path / "model")))
    launcher = (Path(BASEDIR) / "launch_chffrplus.sh").read_text().split("function agnos_init")[0]
    (tmp_path / "launch.sh").write_text(launcher)
    version = subprocess.check_output(["bash", "-c", 'unset AGNOS_VERSION; source launch_env.sh; echo "$AGNOS_VERSION"'],
                                      cwd=tmp_path, text=True).strip()
    assert (version == "12.8") == blocked
    launch_env = dict(os.environ, TICI_AGNOS_MIGRATE="0")
    result = subprocess.run(["bash", "launch.sh"], cwd=tmp_path, capture_output=True, env=launch_env)
    assert result.returncode == int(blocked)
    if device == "tici":
      (tmp_path / "VERSION").write_text("20.8.3\n")
      subprocess.run(["bash", "launch.sh"], cwd=tmp_path, check=True, env=launch_env)
      (tmp_path / "VERSION").write_text("12.8\n")
      launch_env["TICI_AGNOS_MIGRATE"] = "1"
      subprocess.run(["bash", "launch.sh"], cwd=tmp_path, check=True, env=launch_env)

  def test_hardware_channel(self):
    assert build_metadata_from_dict({"channel": "codex/tici-v1"}).channel_type == "tici"
    assert build_metadata_from_dict({"channel": "master-tici"}).channel_type == "tici"
    assert build_metadata_from_dict({"channel": "master"}).channel_type != "tici"

  def test_tici_refuses_incompatible_update(self, mocker):
    mocker.patch.object(HARDWARE, "get_device_type", return_value="tici")
    mocker.patch.object(HARDWARE, "get_os_version", return_value="12.8")
    mocker.patch.object(updated, "run", return_value="20.8")
    flash = mocker.patch("openpilot.common.hardware.comma.agnos.flash_agnos_update")
    with self.assertRaisesRegex(RuntimeError, "AGNOS"):
      updated.handle_agnos_update()
    flash.assert_not_called()

  def test_c3_manifest(self, mocker):
    tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
    model = tmp / "model"
    model.write_bytes(b"comma tici\0")
    marker = tmp / "AGNOS"
    marker.touch()
    mocker.patch.object(agnos, "DEVICE_MODEL_PATH", model)
    mocker.patch.object(agnos, "AGNOS_MARKER", marker)
    generic = Path(BASEDIR) / agnos.AGNOS_MANIFEST_FILE
    c3 = generic.resolve().with_name("agnos-c3.json")
    manifest = agnos.load_manifest(str(generic))
    assert manifest == agnos.load_manifest(str(c3))
    assert [p["name"] for p in manifest] == ["xbl", "xbl_config", "abl", "aop", "devcfg", "boot", "system"]
    assert all(p["has_ab"] for p in manifest)
    assert manifest[2]["hash_raw"].startswith("32a21")
    model.write_bytes(b"comma tizi\0")
    assert agnos.load_manifest(str(generic)) != manifest
    with self.assertRaises(RuntimeError):
      agnos.load_manifest(str(c3))
    model.unlink()
    with self.assertRaises(RuntimeError):
      agnos.load_manifest(str(generic))

  def test_reject_wrong_image_before_slot_change(self, mocker):
    tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
    model = tmp / "model"
    model.write_bytes(b"comma tici\0")
    mocker.patch.object(agnos, "DEVICE_MODEL_PATH", model)
    wrong = tmp / "agnos-c3.json"
    wrong.write_bytes((Path(BASEDIR) / agnos.AGNOS_MANIFEST_FILE).read_bytes())
    run = mocker.patch.object(agnos.subprocess, "run")
    activate = mocker.patch.object(agnos.subprocess, "check_output")
    for fn in (agnos.swap, agnos.flash_agnos_update):
      with self.assertRaises(RuntimeError):
        fn(str(wrong), 1, None)
    run.assert_not_called()
    activate.assert_not_called()

  def test_no_h7_recovery_on_tici(self, mocker):
    mocker.patch.object(HARDWARE, "get_device_type", return_value="tici")
    mocker.patch.object(pandad.signal, "signal")
    reset = mocker.patch.object(HARDWARE, "reset_internal_panda")
    recover = mocker.patch.object(HARDWARE, "recover_internal_panda")
    dfu = mocker.patch.object(pandad, "PandaDFU")
    mocker.patch.object(pandad, "tici_serial", return_value="dos")
    mocker.patch.object(pandad, "Panda", wraps=Panda, return_value=mocker.MagicMock())
    mocker.patch.object(pandad, "prepare_dos", side_effect=RuntimeError("wrong MCU"))
    with self.assertRaisesRegex(RuntimeError, "wrong MCU"):
      pandad.main()
    reset.assert_called_once()
    recover.assert_not_called()
    dfu.list.assert_not_called()

  def test_launch_verified_dos(self, mocker):
    mocker.patch.object(HARDWARE, "get_device_type", return_value="tici")
    signals = mocker.patch.object(pandad.signal, "signal")
    mocker.patch.object(HARDWARE, "reset_internal_panda")
    mocker.patch.object(pandad, "tici_serial", return_value="dos")
    mocker.patch.object(pandad, "Panda", return_value=mocker.MagicMock())
    prepare = mocker.patch.object(pandad, "prepare_dos")
    process = mocker.patch.object(pandad.subprocess, "Popen")
    process.return_value.wait.side_effect = lambda: signals.call_args.args[1](pandad.signal.SIGINT, None)
    pandad.main()
    prepare.assert_called_once_with("dos")
    assert process.call_args.args[0] == ["./pandad", "dos"]

  def test_bad_boot_slot(self, mocker):
    mocker.patch.object(agnos.subprocess, "check_output", return_value="unknown")
    with self.assertRaises(RuntimeError):
      agnos.get_target_slot_number()

  def test_usb_identity(self, mocker):
    serial = "a" * 24
    path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "serial"
    path.write_text(serial + "\n")
    mocker.patch.object(pandad, "TICI_USB_SERIAL", path)
    devices = mocker.patch.object(Panda, "usb_list", return_value=["b" * 24, serial])
    assert pandad.tici_serial(timeout=0) == serial
    for invalid in ([], [serial, serial], ["b" * 24]):
      devices.return_value = invalid
      with self.assertRaises(TimeoutError):
        pandad.tici_serial(timeout=0)

  def test_f4_only(self, mocker):
    device = mocker.MagicMock()
    ctor = mocker.patch.object(pandad, "Panda")
    ctor.return_value.__enter__.return_value = device
    ctor.HW_TYPE_DOS = Panda.HW_TYPE_DOS
    ctor.CAN_PACKET_VERSION = device.can_version = Panda.CAN_PACKET_VERSION
    signature = mocker.patch.object(pandad, "get_expected_signature", return_value=b"f4")
    device.get_type.return_value = Panda.HW_TYPE_TRES
    with self.assertRaisesRegex(RuntimeError, "DOS Panda"):
      pandad.prepare_dos("dos")
    ctor.assert_called_once_with("dos", usb_only=True, disable_checks=False, configure_can=False)
    signature.assert_not_called()
    device.get_type.return_value = Panda.HW_TYPE_DOS
    device.get_mcu_type.return_value = McuType.F4
    device.bootstub = False
    device.get_signature.return_value = b"old"
    self.enterContext(patch.dict(os.environ, TICI_PANDA_FLASH="0"))
    with self.assertRaisesRegex(RuntimeError, "bench"):
      pandad.prepare_dos("dos")
    device.flash.assert_not_called()
    os.environ["TICI_PANDA_FLASH"] = "1"
    with self.assertRaisesRegex(RuntimeError, "verification"):
      pandad.prepare_dos("dos")
    device.flash.assert_called_once()
    device.get_signature.return_value = b"f4"
    pandad.prepare_dos("dos")
    signature.assert_called_with(McuType.F4)
    device.health.assert_called_once()
    device.flash.assert_called_once()
    device.recover.assert_not_called()
