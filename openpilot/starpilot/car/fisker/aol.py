"""Fisker Ocean AOL: a long press of RiBtnSouth (the LKAS button) or an ordinary engagement arms steering; East while
engaged is all off.

The Ocean has no lane-keeping switch, and an Ocean without ACC coded has no ACC main, so steering doesn't follow a main:
the driver arms it, as with sunnypilot's MADS. The panda grants the same two gestures itself (safety/modes/fisker_aol.h)
and only keeps a session the host claims.
"""
from opendbc.car import structs
from opendbc.car.fisker.values import CAR, FISKER_META_COUNTRIES, FiskerSafetyFlags, FiskerSafetyMeta
from openpilot.starpilot.aol.intent import AolCardIntent, ButtonType
from openpilot.starpilot.aol.policy import AolVehiclePolicy

AOL_MARK = 32  # alternative_experience: fisker_init registers its AOL policy for exactly this
GearShifter = structs.CarState.GearShifter
FORWARD_GEARS = (GearShifter.drive, GearShifter.eco, GearShifter.sport)  # VCU_GearSig D, E, S
_LONG_AND_STOP = int(FiskerSafetyFlags.LONG_CONTROL | FiskerSafetyFlags.STOP_ASSIST)
PENDING_NS = 200_000_000


def native_param_supported(param) -> bool:
  """Every param the Fisker settings make (opendbc/car/fisker/settings.py); aol_policy.h fisker_aol_param mirrors it."""
  try:
    param = int(param)
  except (TypeError, ValueError):
    return False
  return bool(0 <= param <= 0xFFFF and param & FiskerSafetyFlags.SECOC and (param & _LONG_AND_STOP) != _LONG_AND_STOP and
              (param >> FiskerSafetyMeta.SIDE_SHIFT) & 0x3 != 0x3 and
              param >> FiskerSafetyMeta.COUNTRY_SHIFT <= len(FISKER_META_COUNTRIES))


def qualified(cp, *, marked_only=False):
  try:
    if (
      cp.brand != 'fisker'
      or cp.carFingerprint != CAR.FISKER_OCEAN
      or cp.passive
      or cp.notCar
      or cp.dashcamOnly
      or cp.steerControlType != structs.CarParams.SteerControlType.angle
      or len(cp.safetyConfigs) != 1
      or cp.alternativeExperience not in ((AOL_MARK,) if marked_only else (0, AOL_MARK))
    ):
      return False
    config = cp.safetyConfigs[0]
    return config.safetyModel == structs.CarParams.SafetyModel.fisker and native_param_supported(config.safetyParam)
  except (AttributeError, TypeError, ValueError, IndexError):
    return False


def policy_for(cp):
  admitted = qualified(cp)
  return AolVehiclePolicy(
    intent_supported=admitted,
    settings_supported=admitted,
    runtime_supported=admitted,
    normal_runtime_supported=admitted,
    ordinary_axis_ack_required=qualified(cp, marked_only=True),
    cruise_main_required=False,
    explicit_latch=admitted,
    alternative_experience_addition=AOL_MARK if admitted else 0,
  )


def native_profile_supported(model, param):
  return model == int(structs.CarParams.SafetyModel.fisker) and native_param_supported(param)


def native_accepts_cp(cp, model, param):
  return qualified(cp, marked_only=True) and native_profile_supported(model, param) and param == cp.safetyConfigs[0].safetyParam


def ordinary_axis_request_allowed(cp, state):
  return qualified(cp, marked_only=True) and state.canValid and not state.canTimeout and not state.steerFaultPermanent


def temporary_restriction(cp, state):
  """The panda denies steering here without ending the driver's session."""
  return bool(
    state is not None
    and qualified(cp, marked_only=True)
    and state.canValid
    and not state.canTimeout
    and not state.steerFaultPermanent
    and (state.gearShifter not in FORWARD_GEARS or state.steerFaultTemporary or state.vehicleSensorsInvalid)
  )


def native_latch_rejected(cp, native):
  return qualified(cp, marked_only=True) and native.requestedLateral and not native.lateralAllowed


def retain_on_native_denial(cp, native, state):
  return temporary_restriction(cp, state)


def native_observation(native, *, latched, panda_ready, restricted, now_ns, pending_since_ns):
  """Only a lateral request the panda keeps refusing ends the session; with steering paused there's nothing to judge."""
  lost = not panda_ready or native is None
  if not latched or lost or restricted or not native.requestedLateral or native.lateralAllowed:
    return 0, lost, False
  pending_since_ns = pending_since_ns or now_ns
  return pending_since_ns, False, now_ns - pending_since_ns >= PENDING_NS


class FiskerCardIntent(AolCardIntent):
  """South long press toggles steering; an engagement arms it; North/East only drive the ACC, except East's all off."""
  observe_stock_engagement = True
  default_main_toggle = False  # North and East bring the ACC up or cancel it: no steering toggle

  def __init__(self, settings):
    self.east_all_off = False
    super().__init__(settings, explicit_latch=True)

  def observe_vehicle_state(self, car_state):
    # East pressed with the cruise engaged: the panda hands it to the ADAS as North, which cancels the ACC
    self.east_all_off = bool(getattr(car_state, 'east_all_off', False))

  def update(self, CS, **kwargs):
    steering = not self.pause_lateral and (self.allowed_latch or kwargs.get('standard_enabled', False))
    if CS.gearShifter not in FORWARD_GEARS and not steering and any(
        event.type == ButtonType.lkas and event.pressed for event in CS.buttonEvents):
      # The panda grants South only in a forward gear (fisker_aol_observe_buttons): a press in P/R/N arms nothing
      state = structs.CarState(**CS.to_dict())
      state.buttonEvents = [structs.CarState.ButtonEvent(**event.to_dict()) for event in CS.buttonEvents
                            if not (event.type == ButtonType.lkas and event.pressed)]
      CS = state.as_reader()
    super().update(CS, **kwargs)
    if self.east_all_off and CS.canValid and not CS.canTimeout:
      self._record_latch_clear('east_all_off')
      self.allowed_latch = False
      self.pause_lateral = False
      self._withdraw_full_engagement()

  def observe_full_engagement(self, CS, **kwargs):
    # North and East are how the Ocean engages its ACC, often still held when it engages: not a manual gesture
    # that withholds the engagement's arm. East's all off withdraws it in update().
    if not self._main_held and not any(event.type == ButtonType.mainCruise for event in CS.buttonEvents):
      super().observe_full_engagement(CS, **kwargs)
      return
    state = structs.CarState(**CS.to_dict())
    state.buttonEvents = [structs.CarState.ButtonEvent(**event.to_dict()) for event in CS.buttonEvents
                          if event.type != ButtonType.mainCruise]
    main_held, self._main_held = self._main_held, False
    try:
      super().observe_full_engagement(state.as_reader(), **kwargs)
    finally:
      self._main_held = main_held


def create_intent(cp, settings):
  return FiskerCardIntent(settings)
