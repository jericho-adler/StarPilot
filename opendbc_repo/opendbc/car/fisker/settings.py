"""
The Fisker settings, from Params, into CarParams.

sunnypilot kept these in CarParamsSP (flags and a second safety param). StarPilot has neither, so the options go
into CP.flags (FiskerFlags) and the panda's options into the one safety param (FiskerSafetyFlags and the ADASIS META
fields, FiskerSafetyMeta). card calls initialize() right after the car interface is built, before CarParams is
published and before the CarState parsers are made. Every flag is stored in whichever polarity makes a missing
setting the shipped default.
"""
from opendbc.car import structs
from opendbc.car.fisker.values import FiskerFlags, FiskerSafetyFlags, FiskerSafetyMeta, meta_safety_param

# Settings read by initialize(), with their defaults (as Params stores them)
SETTINGS: dict[str, str] = {
  "FiskerACCAutoSpeed": "1",
  "FiskerACCTerrain": "0",
  "FiskerLateralType": "0",
  "FiskerBasicCruise": "0",
  "FiskerStopAssist": "0",
  "FiskerSpeedLimitUnit": "0",
  "FiskerTrafficSide": "0",
  "FiskerCountryCode": "0",
}

_META_MASK = (0x3 << FiskerSafetyMeta.UNIT_SHIFT) | (0x3 << FiskerSafetyMeta.SIDE_SHIFT) | (0xFF << FiskerSafetyMeta.COUNTRY_SHIFT)
_OPTION_FLAGS = (FiskerFlags.ACC_AUTO_SPEED_OFF | FiskerFlags.ACC_TERRAIN_ON | FiskerFlags.LAT_CTRL_LCA |
                 FiskerFlags.VCU_BASIC_CRUISE | FiskerFlags.STOP_ASSIST)


def _int(params_dict: dict, key: str, allowed: range) -> int:
  default = int(SETTINGS[key])
  value = params_dict.get(key, default)
  if isinstance(value, (bytes, bytearray)):
    value = value.decode(errors="ignore")
  if isinstance(value, bool):
    value = int(value)
  try:
    value = int(float(value))
  except (TypeError, ValueError):
    return default
  return value if value in allowed else default


def initialize(CP: structs.CarParams, params_dict: dict) -> None:
  """Apply the Fisker settings to CP. Idempotent: the bits it owns are cleared first."""
  if CP.brand != "fisker":
    return

  flags = int(CP.flags) & ~int(_OPTION_FLAGS)
  # FiskerACCAutoSpeed: default on. Flag set only when the setting is turned off.
  if _int(params_dict, "FiskerACCAutoSpeed", range(2)) != 1:
    flags |= FiskerFlags.ACC_AUTO_SPEED_OFF
  # FiskerACCTerrain: default off (the spoof passes the ICC's byte-6 bit 0 through unchanged).
  if _int(params_dict, "FiskerACCTerrain", range(2)) == 1:
    flags |= FiskerFlags.ACC_TERRAIN_ON
  # FiskerLateralType: default 0 (LKA, Typ=1); 1 selects LCA/TJA (Typ=3), experimental on the Ocean's EPS.
  if _int(params_dict, "FiskerLateralType", range(2)) == 1:
    flags |= FiskerFlags.LAT_CTRL_LCA

  if not CP.safetyConfigs:
    CP.flags = int(flags)
    return
  safety_param = int(CP.safetyConfigs[0].safetyParam)
  safety_param &= ~int(FiskerSafetyFlags.VCU_BASIC_CRUISE | FiskerSafetyFlags.STOP_ASSIST) & ~_META_MASK

  # FiskerBasicCruise: for Oceans without ACC coded, whose ADAS ACC never leaves Off: the VCU's basic hold-speed
  # cruise (VCU_0x358) engages openpilot too, in carstate and in panda safety.
  if _int(params_dict, "FiskerBasicCruise", range(2)) == 1:
    flags |= FiskerFlags.VCU_BASIC_CRUISE
    safety_param |= FiskerSafetyFlags.VCU_BASIC_CRUISE

  # FiskerStopAssist: with the car's own ACC driving, slow for a predicted stop by lowering the ACC's request.
  if _int(params_dict, "FiskerStopAssist", range(2)) == 1 and not CP.openpilotLongitudinalControl:
    flags |= FiskerFlags.STOP_ASSIST
    safety_param |= FiskerSafetyFlags.STOP_ASSIST

  # The head unit's map metadata (ICC_0x362), which the ADAS reads the unit of speed-limit signs from, is blank on UK
  # cars (km/h, no country), so 30 mph signs set ACC to 30 km/h. Panda fixes it up on its way to the ADAS.
  safety_param |= meta_safety_param(_int(params_dict, "FiskerSpeedLimitUnit", range(4)),
                                    _int(params_dict, "FiskerTrafficSide", range(3)),
                                    _int(params_dict, "FiskerCountryCode", range(1000)))

  CP.flags = int(flags)
  CP.safetyConfigs[0].safetyParam = int(safety_param)
