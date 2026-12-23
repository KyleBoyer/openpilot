"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

import pytest
from pytest_mock import MockerFixture

from cereal import custom, log
from opendbc.car import structs
from openpilot.common.realtime import DT_CTRL
from openpilot.sunnypilot.mads.helpers import MadsSteeringModeOnBrake
from openpilot.sunnypilot.mads.mads import EYESIGHT_SOFT_DISABLE_HOLDOFF_FRAMES, ModularAssistiveDrivingSystem
from openpilot.sunnypilot.mads.state import StateMachine, SOFT_DISABLE_TIME
from openpilot.selfdrive.car.car_specific import CarSpecificEvents
from openpilot.selfdrive.selfdrived.events import ET, NormalPermanentAlert, Events
from openpilot.sunnypilot.selfdrive.selfdrived.events import EventsSP, EVENTS_SP

State = custom.ModularAssistiveDrivingSystem.ModularAssistiveDrivingSystemState
EventName = log.OnroadEvent.EventName
EventNameSP = custom.OnroadEventSP.EventName
GearShifter = structs.CarState.GearShifter
ButtonType = structs.CarState.ButtonEvent.Type

# The event types that maintain the current state
MAINTAIN_STATES = {State.enabled: (None,), State.disabled: (None,), State.softDisabling: (ET.SOFT_DISABLE,),
                   State.paused: (None,), State.overriding: (ET.OVERRIDE_LATERAL,)}
ALL_STATES = (State.schema.enumerants.values())
# The event types checked in DISABLED section of state machine
ENABLE_EVENT_TYPES = (ET.ENABLE, ET.OVERRIDE_LATERAL)


def make_event(event_types):
  event = {}
  for ev in event_types:
    event[ev] = NormalPermanentAlert("alert")
  EVENTS_SP[0] = event
  return 0


class MockMADS:
  def __init__(self, mocker: MockerFixture):
    self.selfdrive = mocker.MagicMock()
    self.selfdrive.state_machine = mocker.MagicMock()
    self.selfdrive.events = Events()
    self.selfdrive.events_sp = EventsSP()


class TestMADSStateMachine:
  @pytest.fixture(autouse=True)
  def setup_method(self, mocker: MockerFixture):
    # make_event temporarily replaces the real lkasEnable event at index zero.
    mocker.patch.dict(EVENTS_SP)
    self.mads = MockMADS(mocker)
    self.state_machine = StateMachine(self.mads)
    self.events = self.mads.selfdrive.events
    self.events_sp = self.mads.selfdrive.events_sp
    self.mads.selfdrive.state_machine.soft_disable_timer = int(SOFT_DISABLE_TIME / DT_CTRL)

  def clear_events(self):
    self.events.clear()
    self.events_sp.clear()

  def test_immediate_disable(self):
    for state in ALL_STATES:
      for et in MAINTAIN_STATES[state]:
        self.events_sp.add(make_event([et, ET.IMMEDIATE_DISABLE]))
        self.state_machine.state = state
        self.state_machine.update()
        assert State.disabled == self.state_machine.state
        self.clear_events()

  def test_user_disable(self):
    for state in ALL_STATES:
      for et in MAINTAIN_STATES[state]:
        self.events_sp.add(make_event([et, ET.USER_DISABLE]))
        self.state_machine.state = state
        self.state_machine.update()
        assert State.disabled == self.state_machine.state
        self.clear_events()

  def test_user_disable_to_paused(self):
    paused_events = (EventNameSP.silentLkasDisable, )
    for state in ALL_STATES:
      for et in MAINTAIN_STATES[state]:
        self.events_sp.add(make_event([et, ET.USER_DISABLE]))
        for en in paused_events:
          self.events_sp.add(en)
          self.state_machine.state = state
          self.state_machine.update()
          final_state = State.paused if self.events_sp.has(en) and state != State.disabled else State.disabled
          assert self.state_machine.state == final_state
          self.clear_events()

  def test_soft_disable(self):
    for state in ALL_STATES:
      for et in MAINTAIN_STATES[state]:
        self.events_sp.add(make_event([et, ET.SOFT_DISABLE]))
        self.state_machine.state = state
        self.state_machine.update()
        assert self.state_machine.state == State.disabled if state == State.disabled else State.softDisabling
        self.clear_events()

  def test_soft_disable_timer(self):
    self.state_machine.state = State.enabled
    self.events_sp.add(make_event([ET.SOFT_DISABLE]))
    self.state_machine.update()
    for _ in range(int(SOFT_DISABLE_TIME / DT_CTRL)):
      assert self.state_machine.state == State.softDisabling
      self.mads.selfdrive.state_machine.soft_disable_timer -= 1
      self.state_machine.update()

    assert self.state_machine.state == State.disabled
    self.clear_events()

  def test_no_entry(self):
    for et in ENABLE_EVENT_TYPES:
      self.events_sp.add(make_event([ET.NO_ENTRY, et]))
      self.state_machine.update()
      assert self.state_machine.state == State.disabled
      self.clear_events()

  def test_no_entry_paused(self):
    self.state_machine.state = State.paused
    self.events_sp.add(make_event([ET.NO_ENTRY]))
    self.state_machine.update()
    assert self.state_machine.state == State.paused
    self.clear_events()

  def test_override_lateral(self):
    self.state_machine.state = State.enabled
    self.events_sp.add(make_event([ET.OVERRIDE_LATERAL]))
    self.state_machine.update()
    assert self.state_machine.state == State.overriding
    self.clear_events()

  def test_paused_to_enabled(self):
    self.state_machine.state = State.paused
    self.events_sp.add(make_event([ET.ENABLE]))
    self.state_machine.update()
    assert self.state_machine.state == State.enabled
    self.clear_events()

  def test_maintain_states(self):
    for state in ALL_STATES:
      for et in MAINTAIN_STATES[state]:
        self.state_machine.state = state
        self.events_sp.add(make_event([et]))
        self.state_machine.update()
        assert self.state_machine.state == state
        self.clear_events()


class TestMADSManumaticGear:
  @staticmethod
  def build_mads(brand):
    mads = ModularAssistiveDrivingSystem.__new__(ModularAssistiveDrivingSystem)
    mads.CP = structs.CarParams(brand=brand)
    mads.events = Events()
    mads.events.add(EventName.wrongGear)
    return mads

  def test_subaru_manumatic_allows_lateral(self):
    mads = self.build_mads("subaru")
    CS = structs.CarState(gearShifter=GearShifter.manumatic)

    mads.allow_subaru_manumatic_lateral(CS)

    assert not mads.events.has(EventName.wrongGear)

  def test_subaru_manumatic_still_blocks_standard_engagement(self):
    CP = structs.CarParams(brand="subaru")
    CS = structs.CarState(gearShifter=GearShifter.manumatic)
    events = CarSpecificEvents(CP).update(CS, structs.CarState(), structs.CarControl())

    assert events.has(EventName.wrongGear)

  @pytest.mark.parametrize(("brand", "gear"), (
    ("subaru", GearShifter.drive),
    ("toyota", GearShifter.manumatic),
  ))
  def test_other_gear_or_brand_keeps_wrong_gear(self, brand, gear):
    mads = self.build_mads(brand)
    CS = structs.CarState(gearShifter=gear)

    mads.allow_subaru_manumatic_lateral(CS)

    assert mads.events.has(EventName.wrongGear)


class TestMADSEyesightSoftDisable:
  @staticmethod
  def build_mads(mocker: MockerFixture, brand="subaru", soft_disable=False):
    mads = ModularAssistiveDrivingSystem.__new__(ModularAssistiveDrivingSystem)
    mads.CP = structs.CarParams(brand=brand)
    mads.selfdrive = mocker.MagicMock()
    mads.selfdrive.enabled = False
    mads.selfdrive.enabled_prev = False
    mads.selfdrive.CS_prev = structs.CarState()
    mads.selfdrive.sm = {
      'pandaStates': [],
      'carStateSP': mocker.MagicMock(subaruEyesightSoftDisable=soft_disable),
    }
    mads.events = Events()
    mads.events_sp = EventsSP()
    mads.enabled = False
    mads.active = False
    mads.allow_always = False
    mads.no_main_cruise = False
    mads.main_enabled_toggle = True
    mads.unified_engagement_mode = False
    mads.disengage_on_accelerator = False
    mads.steering_mode_on_brake = MadsSteeringModeOnBrake.REMAIN_ACTIVE
    mads.lateral_mismatch_counter = 0
    mads.eyesight_soft_disable_counter = 0
    mads.state_machine = StateMachine(mads)
    return mads

  @staticmethod
  def main_cruise_rising_edge(mads, buttons=()):
    """Feed one frame where cruiseState.available goes False -> True."""
    mads.selfdrive.CS_prev = structs.CarState(cruiseState=structs.CarState.CruiseState(available=False))
    CS = structs.CarState(cruiseState=structs.CarState.CruiseState(available=True), buttonEvents=list(buttons))
    mads.data_sample()
    mads.update_events(CS)
    return CS

  def test_healthy_eyesight_engages_on_main_cruise(self, mocker: MockerFixture):
    mads = self.build_mads(mocker)
    self.main_cruise_rising_edge(mads)

    assert EventNameSP.lkasEnable in mads.events_sp.names

  def test_soft_disable_blocks_main_cruise_engage(self, mocker: MockerFixture):
    mads = self.build_mads(mocker, soft_disable=True)
    self.main_cruise_rising_edge(mads)

    assert EventNameSP.lkasEnable not in mads.events_sp.names

  def test_holdoff_outlasts_the_bit_then_expires(self, mocker: MockerFixture):
    mads = self.build_mads(mocker, soft_disable=True)
    mads.data_sample()
    mads.selfdrive.sm['carStateSP'].subaruEyesightSoftDisable = False

    # EyeSight can clear the bit before it stops publishing bogus cruise state
    for _ in range(EYESIGHT_SOFT_DISABLE_HOLDOFF_FRAMES - 3):
      mads.data_sample()
    assert mads.block_main_cruise_enable()

    self.main_cruise_rising_edge(mads)
    assert EventNameSP.lkasEnable not in mads.events_sp.names

    for _ in range(3):
      mads.data_sample()
    assert not mads.block_main_cruise_enable()

    mads.events_sp.clear()
    self.main_cruise_rising_edge(mads)
    assert EventNameSP.lkasEnable in mads.events_sp.names

  def test_lkas_button_still_engages_while_soft_disabled(self, mocker: MockerFixture):
    mads = self.build_mads(mocker, soft_disable=True)
    press = structs.CarState.ButtonEvent(pressed=True, type=ButtonType.lkas)
    self.main_cruise_rising_edge(mads, buttons=(press,))

    assert EventNameSP.lkasEnable in mads.events_sp.names

  def test_soft_disable_does_not_block_disengage(self, mocker: MockerFixture):
    mads = self.build_mads(mocker, soft_disable=True)
    mads.enabled = True
    mads.selfdrive.CS_prev = structs.CarState(cruiseState=structs.CarState.CruiseState(available=True))
    CS = structs.CarState(cruiseState=structs.CarState.CruiseState(available=False))
    mads.data_sample()
    mads.update_events(CS)

    assert EventNameSP.lkasDisable in mads.events_sp.names

  def test_other_brands_ignore_the_flag(self, mocker: MockerFixture):
    mads = self.build_mads(mocker, brand="toyota", soft_disable=True)
    self.main_cruise_rising_edge(mads)

    assert EventNameSP.lkasEnable in mads.events_sp.names
