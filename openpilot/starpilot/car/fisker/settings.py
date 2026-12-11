"""
The Fisker settings, from Params into CarParams, at car start.

card calls apply_settings() from its pre-create hook, before the car interface (and its CarState parsers and
controller) is built and before CarParams is published. The mapping itself lives in opendbc
(opendbc/car/fisker/settings.py) so it is tested with the car port; this side only reads Params, including the
ADASIS META settings that follow the GPS country while FiskerAdasAuto is on (region.py).
"""
from opendbc.car.fisker.settings import SETTINGS, initialize
from openpilot.common.swaglog import cloudlog
from openpilot.starpilot.car.fisker.region import auto_adas_meta

# Every Fisker key StarPilot's Params knows (common/params_keys.h), for the settings UI and tests
KEYS = (
  *SETTINGS,
  "FiskerAdasAuto",
  "FiskerAdasAutoCountry",
  "FiskerOverrideTorque",
)


def read_params(params) -> dict[str, str]:
  values: dict[str, str] = {}
  for key in SETTINGS:
    try:
      value = params.get(key, return_default=True)
    except Exception:
      cloudlog.exception(f"fisker: can't read {key}")
      continue
    if value is not None:
      values[key] = value
  # the ADAS's map metadata settings from the country the car is in, when they're on Auto
  values.update({k: str(v) for k, v in (auto_adas_meta(params) or {}).items()})
  return values


def apply_settings(CP, params) -> None:
  """Never raises: a car start mustn't depend on the settings; the defaults are the port's baseline."""
  try:
    initialize(CP, read_params(params))
  except Exception:
    cloudlog.exception("fisker: settings not applied, using the defaults")
