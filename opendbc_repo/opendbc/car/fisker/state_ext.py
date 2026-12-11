"""
State the sunnypilot Fisker port published in CarStateSP. StarPilot has no CarStateSP, so the port keeps it here:
carstate fills CarState.ext every update (route turns, steering yield, stop assist) and card can read it.
"""
from dataclasses import dataclass, field
from enum import StrEnum, auto


class StopAssistState(StrEnum):
  off = auto()
  slowing = auto()      # lowering the car's own ACC request for a predicted stop
  brakeToStop = auto()  # still slowing, the driver should brake to finish the stop


class TurnDirection(StrEnum):
  none = auto()
  turnLeft = auto()
  turnRight = auto()


@dataclass
class RouteTurn:
  # the next turn on the car's own navigation route (the head unit's ADASIS horizon)
  Direction = TurnDirection
  direction: TurnDirection = TurnDirection.none
  distance: float = 0.0  # m along the road to the turn point, negative once past it


@dataclass
class CarStateExt:
  routeTurn: RouteTurn = field(default_factory=RouteTurn)
  steeringYielded: bool = False  # lateral engaged, but the port has stopped steering and left the wheel to the driver
  stopAssist: StopAssistState = StopAssistState.off
