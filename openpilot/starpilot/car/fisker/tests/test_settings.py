import json

from opendbc.car.fisker.interface import CarInterface
from opendbc.car.fisker.values import CAR, FISKER_META_COUNTRIES, FiskerFlags, FiskerSafetyFlags, FiskerSafetyMeta
from openpilot.starpilot.car.fisker.settings import KEYS, apply_settings, read_params
from openpilot.starpilot.car.fisker.ui_settings import BOOL_SETTINGS


class FakeParams:
  DEFAULTS = {"FiskerACCAutoSpeed": "1", "FiskerAdasAuto": "1"}

  def __init__(self, **values):
    self.values = dict(values)

  def get(self, key, block=False, return_default=False):
    if key in self.values:
      return self.values[key]
    return self.DEFAULTS.get(key, "0") if return_default and key.startswith("Fisker") else None

  def get_bool(self, key, block=False):
    return self.get(key, return_default=True) in ("1", b"1", True)

  def put(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


def car_params():
  return CarInterface.get_non_essential_params(CAR.FISKER_OCEAN)


def country(param):
  index = (param >> FiskerSafetyMeta.COUNTRY_SHIFT) & 0xFF
  return FISKER_META_COUNTRIES[index - 1] if index else 0


def test_defaults_are_the_baseline():
  CP = car_params()
  apply_settings(CP, FakeParams())
  assert CP.flags == 0
  assert CP.safetyConfigs[0].safetyParam == FiskerSafetyFlags.SECOC


def test_settings_reach_carparams():
  CP = car_params()
  apply_settings(CP, FakeParams(FiskerBasicCruise="1", FiskerACCAutoSpeed="0", FiskerACCTerrain="1", FiskerLateralType="1",
                                FiskerAdasAuto="0", FiskerSpeedLimitUnit="1", FiskerTrafficSide="1", FiskerCountryCode="826"))
  assert CP.flags & FiskerFlags.VCU_BASIC_CRUISE and CP.flags & FiskerFlags.ACC_AUTO_SPEED_OFF
  assert CP.flags & FiskerFlags.ACC_TERRAIN_ON and CP.flags & FiskerFlags.LAT_CTRL_LCA
  p = CP.safetyConfigs[0].safetyParam
  assert p & FiskerSafetyFlags.VCU_BASIC_CRUISE and p & FiskerSafetyFlags.SECOC
  assert ((p >> FiskerSafetyMeta.UNIT_SHIFT) & 3, (p >> FiskerSafetyMeta.SIDE_SHIFT) & 3, country(p)) == (1, 1, 826)


def test_auto_country_overrides_the_manual_settings():
  fix = json.dumps({"latitude": 48.8566, "longitude": 2.3522})   # Paris
  params = FakeParams(LastGPSPosition=fix, FiskerSpeedLimitUnit="1", FiskerTrafficSide="1", FiskerCountryCode="826")
  CP = car_params()
  apply_settings(CP, params)
  p = CP.safetyConfigs[0].safetyParam
  assert ((p >> FiskerSafetyMeta.UNIT_SHIFT) & 3, (p >> FiskerSafetyMeta.SIDE_SHIFT) & 3, country(p)) == (2, 2, 250)
  assert params.values["FiskerAdasAutoCountry"] == "France"


def test_unreadable_params_never_raise():
  class Broken(FakeParams):
    def get(self, key, block=False, return_default=False):
      raise RuntimeError("params")
  CP = car_params()
  apply_settings(CP, Broken())
  assert CP.safetyConfigs[0].safetyParam == FiskerSafetyFlags.SECOC
  assert read_params(Broken()) == {}


def test_other_brands_untouched():
  from opendbc.car.toyota.interface import CarInterface as ToyotaInterface
  CP = ToyotaInterface.get_non_essential_params("TOYOTA_RAV4")
  flags, param = CP.flags, CP.safetyConfigs[0].safetyParam
  apply_settings(CP, FakeParams(FiskerBasicCruise="1", FiskerCountryCode="826"))
  assert (CP.flags, CP.safetyConfigs[0].safetyParam) == (flags, param)


def test_every_setting_is_a_param_key():
  # every key the port reads or the UI writes must be in params_keys.h, or Params raises on it
  import pathlib
  keys_h = (pathlib.Path(__file__).parents[4] / "common" / "params_keys.h").read_text()
  for key in (*KEYS, *BOOL_SETTINGS):
    assert f'{{"{key}", ' in keys_h, key
