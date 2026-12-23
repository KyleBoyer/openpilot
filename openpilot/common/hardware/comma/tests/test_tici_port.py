import subprocess
from pathlib import Path

import tempfile
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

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
    result = subprocess.run(["bash", "launch.sh"], cwd=tmp_path, capture_output=True)
    assert result.returncode == int(blocked)

  def test_tici_refuses_incompatible_update(self, mocker):
    mocker.patch.object(HARDWARE, "get_device_type", return_value="tici")
    mocker.patch.object(HARDWARE, "get_os_version", return_value="12.8")
    mocker.patch.object(updated, "run", return_value="20.8")
    flash = mocker.patch("openpilot.common.hardware.comma.agnos.flash_agnos_update")
    with self.assertRaisesRegex(RuntimeError, "AGNOS"):
      updated.handle_agnos_update()
    flash.assert_not_called()

  def test_no_h7_recovery_on_tici(self, mocker):
    mocker.patch.object(HARDWARE, "get_device_type", return_value="tici")
    reset = mocker.patch.object(HARDWARE, "reset_internal_panda")
    recover = mocker.patch.object(HARDWARE, "recover_internal_panda")
    dfu = mocker.patch.object(pandad, "PandaDFU")
    with self.assertRaisesRegex(RuntimeError, "DOS Panda"):
      pandad.main()
    reset.assert_not_called()
    recover.assert_not_called()
    dfu.list.assert_not_called()
