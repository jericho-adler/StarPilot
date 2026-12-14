"""Fisker Ocean AOL: admission for the Ocean's own profile, and steering armed by the driver, not a main."""
from dataclasses import replace
from itertools import product
from types import SimpleNamespace

import pytest
from opendbc.car import structs
from opendbc.car.fisker.interface import CarInterface
from opendbc.car.fisker.settings import initialize
from opendbc.car.fisker.values import CAR, FISKER_META_COUNTRIES, FiskerSafetyFlags
from openpilot.starpilot.aol import vehicle
from openpilot.starpilot.aol.card_native import aol_configuration
from openpilot.starpilot.aol.intent import AOL_TOGGLE, ButtonType, read_settings
from openpilot.starpilot.car.fisker import aol

GearShifter = structs.CarState.GearShifter
FISKER = int(structs.CarParams.SafetyModel.fisker)


def params(alternative=32, settings=None, long=False):
  cp = CarInterface.get_non_essential_params(CAR.FISKER_OCEAN)
  if long:
    cp.openpilotLongitudinalControl = True
    cp.safetyConfigs[0].safetyParam |= FiskerSafetyFlags.LONG_CONTROL.value
  initialize(cp, settings or {})
  cp.alternativeExperience = alternative
  return cp


def test_only_the_ocean_profile_is_admitted():
  assert aol.qualified(params(), marked_only=True)
  assert aol.qualified(params(alternative=0)) and not aol.qualified(params(alternative=0), marked_only=True)
  for alternative in (1, 16, 33, 48):
    assert not aol.qualified(params(alternative=alternative))
  cp = params()
  cp.safetyConfigs[0].safetyParam &= ~FiskerSafetyFlags.SECOC.value
  assert not aol.qualified(cp)
  for field in ('passive', 'dashcamOnly', 'notCar'):
    cp = params()
    setattr(cp, field, True)
    assert not aol.qualified(cp)
  cp = params()
  cp.brand = 'volvo'
  assert not aol.qualified(cp)


def test_policy():
  policy = aol.policy_for(params())
  assert policy.intent_supported and policy.settings_supported and policy.runtime_supported
  assert policy.explicit_latch and not policy.cruise_main_required
  assert policy.alternative_experience_addition == 32
  assert vehicle.policy_for(params()) == policy
  assert not aol.policy_for(params(alternative=1)).intent_supported
  assert aol.policy_for(params(alternative=1)).alternative_experience_addition == 0


@pytest.mark.parametrize('basic, stop, long, unit, side', product((0, 1), (0, 1), (False, True), range(4), range(3)))
def test_every_settings_param_is_a_native_profile(basic, stop, long, unit, side):
  for country in (0, FISKER_META_COUNTRIES[0], 826, 840, FISKER_META_COUNTRIES[-1]):
    cp = params(settings={'FiskerBasicCruise': str(basic), 'FiskerStopAssist': str(stop), 'FiskerSpeedLimitUnit': str(unit),
                          'FiskerTrafficSide': str(side), 'FiskerCountryCode': str(country)}, long=long)
    param = int(cp.safetyConfigs[0].safetyParam)
    assert aol.native_profile_supported(FISKER, param), hex(param)
    assert aol.native_accepts_cp(cp, FISKER, param)
    assert vehicle.native_matches_cp(cp, FISKER, param)
    assert not aol.native_accepts_cp(cp, FISKER, param ^ FiskerSafetyFlags.VCU_BASIC_CRUISE.value)


def test_exact_native_profile():
  # aol_policy.h fisker_aol_param: the same words
  for word in (0x0002, 0x0003, 0x0006, 0x000A, 0x00B2, 0xEA9A, 0xEAAB):
    assert aol.native_profile_supported(FISKER, word), hex(word)
  for word in (0x0000, 0x0001, 0x0007, 0x00C2, 0xEB02, 0xFF02, -1, 0x10002):
    assert not aol.native_profile_supported(FISKER, word), hex(word)
  assert not aol.native_profile_supported(int(structs.CarParams.SafetyModel.volvo), 0x0002)
  assert not vehicle.native_matches_cp(params(alternative=0), FISKER, int(params().safetyConfigs[0].safetyParam))


@pytest.mark.parametrize('kwargs, restricted', [
  ({'gearShifter': GearShifter.drive}, False),
  ({'gearShifter': GearShifter.eco}, False),
  ({'gearShifter': GearShifter.sport}, False),
  ({'gearShifter': GearShifter.reverse}, True),
  ({'gearShifter': GearShifter.park}, True),
  ({'gearShifter': GearShifter.neutral}, True),
  ({'gearShifter': GearShifter.drive, 'steerFaultTemporary': True}, True),
  ({'gearShifter': GearShifter.reverse, 'steerFaultPermanent': True}, False),
])
def test_temporary_restriction(kwargs, restricted):
  assert aol.temporary_restriction(params(), structs.CarState(canValid=True, **kwargs)) == restricted


def test_native_rejection_only_for_a_refused_request():
  refused = SimpleNamespace(requestedLateral=True, lateralAllowed=False)
  assert aol.native_latch_rejected(params(), refused)
  assert not aol.native_latch_rejected(params(), SimpleNamespace(requestedLateral=False, lateralAllowed=False))
  assert not aol.native_latch_rejected(params(), SimpleNamespace(requestedLateral=True, lateralAllowed=True))
  assert aol.retain_on_native_denial(params(), refused, structs.CarState(canValid=True, gearShifter=GearShifter.reverse))
  assert not aol.retain_on_native_denial(params(), refused, structs.CarState(canValid=True, gearShifter=GearShifter.eco))


def test_native_observation_waits_then_times_out():
  common = {'latched': True, 'panda_ready': True, 'restricted': False}
  refused = SimpleNamespace(requestedLateral=True, lateralAllowed=False)
  assert aol.native_observation(refused, now_ns=1, pending_since_ns=0, **common) == (1, False, False)
  assert aol.native_observation(refused, now_ns=200_000_000, pending_since_ns=1, **common) == (1, False, False)
  assert aol.native_observation(refused, now_ns=200_000_001, pending_since_ns=1, **common) == (1, False, True)
  assert aol.native_observation(None, now_ns=1, pending_since_ns=0, **common)[1]


def test_native_observation_ignores_a_paused_request():
  # steering paused (brake below the pause speed, not in a forward gear): nothing for the panda to refuse
  common = {'latched': True, 'panda_ready': True, 'restricted': False}
  idle = SimpleNamespace(requestedLateral=False, lateralAllowed=False)
  assert aol.native_observation(idle, now_ns=500_000_000, pending_since_ns=1, **common) == (0, False, False)
  granted = SimpleNamespace(requestedLateral=True, lateralAllowed=True)
  assert aol.native_observation(granted, now_ns=500_000_000, pending_since_ns=1, **common) == (0, False, False)


def test_card_selects_the_fisker_handlers():
  card = SimpleNamespace(CP=params())
  _, owners, handlers = aol_configuration(card)
  assert handlers == (aol.native_observation, aol.temporary_restriction)
  assert not any(owners)
  card = SimpleNamespace(CP=params(alternative=0))
  assert aol_configuration(card)[2] is None


def test_wheel_controls_offer_only_the_lkas_button():
  from openpilot.starpilot.controllers.wheel_actions import KEYS, button_reported
  cp = params()
  assert button_reported(cp, 'LKASButtonControl')
  for key in KEYS[1:8]:
    assert not button_reported(cp, key), key


class FakeParams:
  def get_param_path(self, key):
    return '/nonexistent/' + key

  def get_bool(self, key, **kwargs):
    return key == 'AlwaysOnLateral'

  def get(self, key, **kwargs):
    return None


class Driver:
  """One Fisker card intent, stepped like card: vehicle state, update, then the ordinary engagement."""

  def __init__(self, lkas_action=0):
    self.card = aol.create_intent(params(), replace(read_settings(FakeParams()), lkas_action=lkas_action))
    self.now = 0
    self.source = 0
    self.enabled = False
    self.step()

  def step(self, *, buttons=(), available=True, enabled=None, east_all_off=False, gear=GearShifter.drive):
    self.now += 10_000_000
    if enabled is not None:
      self.enabled = enabled
    self.card.observe_vehicle_state(SimpleNamespace(east_all_off=east_all_off))
    state = structs.CarState(canValid=True, gearShifter=gear)
    state.cruiseState.available = available
    state.cruiseState.enabled = self.enabled
    state.buttonEvents = [structs.CarState.ButtonEvent(type=t, pressed=p) for t, p in buttons]
    reader = state.as_reader()
    self.card.update(reader, fault_active=False, native_rejection_ns=0, now_ns=self.now, standard_enabled=self.enabled)
    self.source = self.now - 1
    self.card.observe_full_engagement(reader, enabled=self.enabled, active=self.enabled, source_ns=self.source,
                                      observation_valid=True, now_ns=self.now, fault_active=False)
    return self.card.allowed_latch

  def press(self, button, **kwargs):
    self.step(buttons=((button, True),), **kwargs)
    return self.step(buttons=((button, False),), **kwargs)


def test_intent_is_the_fisker_owner():
  card = Driver().card
  assert isinstance(card, aol.FiskerCardIntent)
  assert card.explicit_latch and card.observe_stock_engagement


def test_south_long_press_toggles_steering_without_any_cruise():
  driver = Driver()
  assert not driver.card.allowed_latch
  # an Ocean without ACC coded: no cruise available at all
  assert driver.press(ButtonType.lkas, available=False)
  assert driver.card.output(structs.CarState(canValid=True, gearShifter=GearShifter.drive))[0]
  assert not driver.press(ButtonType.lkas, available=False)
  assert driver.press(ButtonType.lkas, available=False)


def test_mapped_lkas_toggle_behaves_the_same():
  driver = Driver(lkas_action=AOL_TOGGLE)
  assert driver.press(ButtonType.lkas, available=False)
  assert not driver.press(ButtonType.lkas, available=False)


def test_north_and_east_are_no_steering_toggle():
  driver = Driver()
  assert not driver.press(ButtonType.mainCruise)
  driver.press(ButtonType.lkas)
  assert driver.press(ButtonType.mainCruise)


def test_engagement_arms_steering_that_outlives_the_cruise():
  driver = Driver()
  # North held while the ACC engages, as on the car
  driver.step(buttons=((ButtonType.mainCruise, True),))
  assert driver.step(enabled=True)
  assert driver.step(buttons=((ButtonType.mainCruise, False),))
  assert driver.step(enabled=False)  # brake or North: the ACC ends, steering stays


def test_engagement_with_north_still_held_arms():
  driver = Driver()
  driver.step(buttons=((ButtonType.mainCruise, True),))
  assert driver.step(enabled=True)


def test_east_while_engaged_is_all_off():
  driver = Driver()
  assert driver.step(enabled=True)
  driver.step(buttons=((ButtonType.mainCruise, True),), east_all_off=True)
  assert not driver.card.allowed_latch
  assert not driver.step(buttons=((ButtonType.mainCruise, False),))
  assert not driver.step(enabled=False)
  # the next engagement arms again
  assert driver.step(enabled=True)


def test_south_while_engaged_pauses_steering_until_pressed_again():
  driver = Driver()
  assert driver.step(enabled=True)
  driver.press(ButtonType.lkas)
  assert driver.card.pause_lateral and not driver.card.allowed_latch
  assert driver.press(ButtonType.lkas)
  assert not driver.card.pause_lateral


def test_latch_survives_eco_and_sport_and_pauses_out_of_drive():
  driver = Driver()
  driver.press(ButtonType.lkas, available=False)
  for gear in (GearShifter.eco, GearShifter.sport):
    driver.step(available=False, gear=gear)
    assert driver.card.output(structs.CarState(canValid=True, gearShifter=gear))[0]
  driver.step(available=False, gear=GearShifter.reverse)
  assert driver.card.allowed_latch
  assert not driver.card.output(structs.CarState(canValid=True, gearShifter=GearShifter.reverse))[0]


@pytest.mark.parametrize('gear', [GearShifter.park, GearShifter.reverse, GearShifter.neutral])
def test_south_out_of_a_forward_gear_arms_nothing(gear):
  # the panda grants South only in a forward gear, so the host mustn't arm a latch the panda would refuse in D
  driver = Driver()
  assert not driver.press(ButtonType.lkas, available=False, gear=gear)
  assert not driver.step(available=False)
  assert driver.press(ButtonType.lkas, available=False)


def test_south_out_of_a_forward_gear_still_turns_steering_off():
  driver = Driver()
  assert driver.press(ButtonType.lkas, available=False)
  assert not driver.press(ButtonType.lkas, available=False, gear=GearShifter.reverse)


def test_invalid_can_drops_steering():
  driver = Driver()
  driver.press(ButtonType.lkas, available=False)
  driver.card.update(structs.CarState(canValid=False).as_reader(), fault_active=False, native_rejection_ns=0,
                     now_ns=driver.now + 1)
  assert not driver.card.allowed_latch
