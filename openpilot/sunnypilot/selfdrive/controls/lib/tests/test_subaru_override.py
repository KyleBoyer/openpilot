import pytest

from openpilot.cereal import custom, log
from openpilot.sunnypilot.selfdrive.controls.controlsd_ext import ControlsExt


@pytest.mark.parametrize("mode,ease,blend", [(0, False, False), (1, True, False), (2, False, True), (99, False, False)])
@pytest.mark.parametrize("returning", [False, True])
def test_override_mode_round_trip(mocker, mode, ease, blend, returning):
  controls = ControlsExt.__new__(ControlsExt)
  controls._lead_frame = -1
  controls.return_to_center_assist = mocker.Mock(active=returning)
  controls.subaru_directional_steer_override = True
  controls.subaru_override_mode = mode
  messages = {"radarState": log.RadarState.new_message(), "selfdriveStateSP": custom.SelfdriveStateSP.new_message()}
  sm = mocker.MagicMock(recv_frame={"radarState": 0})
  sm.__getitem__.side_effect = messages.__getitem__
  msg = controls.state_control_ext(sm)
  cc = msg.as_reader()
  assert cc.subaruDirectionalSteerOverride
  assert cc.subaruOverrideEaseBack == ease
  assert cc.subaruOverrideTorqueBlend == blend
  assert cc.subaruReturnToCenterActive == returning
