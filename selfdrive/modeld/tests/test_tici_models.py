import pickle

import numpy as np
import pytest

from openpilot.selfdrive.modeld import dmonitoringmodeld as dm
from openpilot.selfdrive.modeld.modeld import InputQueues
from tinygrad.tensor import Tensor


def test_policy_history():
  history = InputQueues(model_fps=5, env_fps=20, n_frames_input=2)
  shapes = {"features_buffer": (1, 25, 512), "desire_pulse": (1, 25, 8)}
  history.update_dtypes_and_shapes(dict.fromkeys(shapes, np.float32), shapes)
  history.reset()
  for frame in range(1, 105):
    pulse = np.zeros(8, dtype=np.float32)
    if frame in (4, 5, 11, 104):
      pulse[1] = 1
    history.enqueue({"features_buffer": np.full((1, 512), frame, dtype=np.float32), "desire_pulse": pulse})

  inputs = history.get(*shapes)
  assert {k: v.shape for k, v in inputs.items()} == shapes
  np.testing.assert_array_equal(inputs["features_buffer"][0, :, 0], np.arange(8, 105, 4))
  np.testing.assert_array_equal(np.flatnonzero(inputs["desire_pulse"][0, :, 1]), [0, 1, 24])


def test_driver_monitoring_output():
  with dm.MODEL_PKL_PATH.open("rb") as file:
    run = pickle.load(file)
  img = Tensor(np.zeros((1, dm.MODEL_WIDTH * dm.MODEL_HEIGHT), dtype=np.uint8)).realize()
  calib = Tensor(np.zeros((1, dm.CALIB_LEN), dtype=np.float32), device="NPY").realize()
  output = run(input_img=img, calib=calib).contiguous().realize().uop.base.buffer.numpy()
  assert np.isfinite(output).all()
  packet = dm.get_driverstate_packet(output, 1, 0, 0., 0.)
  for driver in (packet.driverStateV2.leftDriverData, packet.driverStateV2.rightDriverData):
    assert len(driver.readyProb) == 4
    assert len(driver.notReadyProb) == 2
    assert all(0 <= p <= 1 for p in [driver.faceProb, *driver.readyProb, *driver.notReadyProb])
  with pytest.raises(ValueError, match="layout"):
    dm.get_driverstate_packet(output[:-1], 1, 0, 0., 0.)
