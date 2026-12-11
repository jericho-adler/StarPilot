"""Parked preferences for the Fisker Ocean (opendbc/car/fisker/settings.py), shown on the vehicle settings page."""
from dataclasses import replace

from openpilot.starpilot.saved_document import commit_exact
from openpilot.starpilot.vehicle_selection import read_selection

# key -> (label, description). All apply at the next car start, like the sunnypilot port's toggles.
BOOL_SETTINGS = {
  "FiskerBasicCruise": ("Basic Cruise Engages",
                        "For Oceans without ACC coded: the car's basic hold-speed cruise engages StarPilot. It holds the set " +
                        "speed and won't slow for traffic. Applies after the next startup."),
  "FiskerACCAutoSpeed": ("ACC Speed Limit Auto Set",
                         "The car's ACC sets its speed from the speed-limit signs it reads. Applies after the next startup."),
  "FiskerACCTerrain": ("ACC Terrain Mode",
                       "Turns on the car's ACC terrain setting in the settings StarPilot sends the ADAS. Applies after the next startup."),
  "FiskerAdasAuto": ("Speed Limit Signs Follow Country",
                     "Tells the ADAS the sign units, traffic side and country of the last GPS fix, so UK 30 mph signs aren't " +
                     "read as 30 km/h. Applies after the next startup."),
  "FiskerLateralType": ("LCA/TJA Steering Request (Experimental)",
                        "Sends StarPilot's steering as an LCA/TJA request instead of LKA. The Ocean's EPS has only been seen to " +
                        "honor LKA. Applies after the next startup."),
}
KEYS = frozenset(BOOL_SETTINGS)


def capability(owner):
  cp = owner.vehicle_params()
  if cp is None or str(cp.brand) != "fisker":
    return None
  selection = read_selection(owner.params)
  return (str(cp.carFingerprint), str(cp.brand), selection.raw) if selection.readable and selection.valid else None


def rows(owner, parked):
  cap = capability(owner)
  if cap is None:
    return []
  out = []
  for key, (label, description) in BOOL_SETTINGS.items():
    row = owner._bool_row(key, label, parked and owner.authority("parked_preferences"), description)
    out.append(replace(row, available=row.available and owner._readable(key), capability=cap))
  return out


def question(request):
  verb = "Enable" if request.value == "On" else "Disable"
  label = BOOL_SETTINGS[request.key][0]
  return f"{verb} {label} after the next startup?"


def apply(owner, request):
  if (request.key not in KEYS or not request.confirmation or request.value not in ("Off", "On") or
      request.dependencies):
    return False

  def authorized():
    return bool(
      owner.authority("parked_preferences")
      and request.capability is not None
      and request.capability == capability(owner)
      and request.vehicle_fingerprint == owner.vehicle_fingerprint()
      and request.expected in (None, b"0", b"1")
    )

  return commit_exact(
    owner.params,
    key=request.key,
    max_bytes=8,
    expected=request.expected,
    raw=b"1" if request.value == "On" else b"0",
    authorized=authorized,
    temp_prefix=".fisker-",
  ).verified
