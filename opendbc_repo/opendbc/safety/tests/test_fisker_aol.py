#!/usr/bin/env python3
"""
Fisker Ocean Always On Lateral (safety/modes/fisker_aol.h): a long press of RiBtnSouth, or an ordinary
engagement while the host steers, grants one lateral session. The host's request only narrows it, steering
needs a fresh forward gear, and the session ends when the host lets go.
"""
import unittest

from opendbc.car.structs import CarParams
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.safety.tests.fisker_common import FiskerSafetyTestCase

AOL = 32
LATERAL, LONGITUDINAL = 1, 2
SECOC, LONG = 2, 1
GEAR_P, GEAR_R, GEAR_N, GEAR_D, GEAR_E, GEAR_S = 1, 3, 2, 4, 6, 7
SOUTH_RELEASED, SOUTH_PRESSED, SOUTH_LONG = 0, 1, 2
ACC_STANDBY, ACC_ACTIVE = 2, 3
ANGLE_ZERO = 12480


def _pkt(addr, bus, data):
  return libsafety_py.make_CANPacket(addr, bus, bytes(data))


class TestFiskerAol(FiskerSafetyTestCase):
  param = SECOC

  def setUp(self):
    self.safety = libsafety_py.libsafety
    self.safety.set_alternative_experience(AOL)
    self.assertEqual(0, self.safety.set_safety_hooks(CarParams.SafetyModel.fisker, self.param))
    self.safety.init_tests()
    self.t = 1_000_000
    self.safety.set_timer(self.t)
    self.safety.set_aol_test_heartbeat(False)
    self.acc = 0
    self.south = SOUTH_RELEASED
    self.gear = GEAR_D

  def tearDown(self):
    self.safety.set_alternative_experience(0)
    self.safety.set_aol_test_heartbeat(False)

  def _advance(self, us):
    self.t += us
    self.safety.set_timer(self.t)

  def _rx(self, addr, bus, data):
    self.assertTrue(self.safety.safety_rx_hook(_pkt(addr, bus, data)))

  def _gear_frame(self, gear):
    d = bytearray(16)
    d[3] = gear & 0x0F
    pkt = _pkt(0x214, 0, d)
    self.assertTrue(self.safety.safety_fwd_modify_hook(pkt))

  def _healthy(self, *, step_us=20_000, gear=True):
    """Every required RX within its bound, with the current button, ACC and gear state."""
    self._advance(step_us)
    self._rx(0x115, 0, bytearray(8))
    speed = bytearray(8)
    speed[5], speed[6] = 0x01, 0x90  # 40 km/h
    self._rx(0x318, 0, speed)
    angle = bytearray(8)
    angle[2], angle[3] = ANGLE_ZERO >> 8, ANGLE_ZERO & 0xFF
    self._rx(0x1C2, 0, angle)
    self._rx(0x1C4, 0, bytearray(8))
    acc = bytearray(8)
    acc[4] = self.acc & 0x0F
    self._rx(0x313, 2, acc)
    mfs = bytearray(8)
    mfs[4] = self.south & 0x03
    self._rx(0x514, 0, mfs)
    if gear:
      self._gear_frame(self.gear)

  def _request(self, request):
    self.safety.aol_set_host_request(request)
    return self.safety.aol_get_permission_mask()

  def _press_south(self, gear=True):
    """A long press: Pressed, then Long_Press, then released."""
    for state in (SOUTH_PRESSED, SOUTH_LONG, SOUTH_RELEASED):
      self.south = state
      self._healthy(gear=gear)

  def _engage(self, engaged=True):
    self.acc = ACC_ACTIVE if engaged else ACC_STANDBY
    self._healthy()

  def _lat_tx(self, active=True):
    d = bytearray(8)
    d[3] = (1 if active else 0) << 6
    return self.safety.safety_tx_hook(_pkt(0x1C0, 0, d))

  def _settle(self):
    self.acc = ACC_STANDBY
    self._healthy()
    self._healthy()

  def test_nothing_without_a_grant(self):
    self._settle()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(0, self._request(LATERAL))
    self.assertEqual(0, self._request(LATERAL | LONGITUDINAL))

  def test_acc_main_is_no_grant(self):
    # Oceans without ACC coded never have a main, so the main grants nothing on any car
    self._settle()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(0, self._request(LATERAL))

  def test_south_long_press_grants_lateral(self):
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    self._healthy()
    self.assertEqual(LATERAL, self._request(LATERAL))

  def test_short_press_is_no_gesture(self):
    self._settle()
    for state in (SOUTH_PRESSED, SOUTH_RELEASED):
      self.south = state
      self._healthy()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(0, self._request(LATERAL))

  def test_press_held_at_init_is_no_gesture(self):
    self.south = SOUTH_LONG
    self._healthy()
    self._healthy()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(0, self._request(LATERAL))
    self.safety.set_aol_test_heartbeat(False)
    self.south = SOUTH_RELEASED
    self._healthy()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))

  def test_press_out_of_a_forward_gear_grants_nothing(self):
    for gear in (GEAR_P, GEAR_R, GEAR_N):
      self.setUp()
      self.gear = gear
      self._settle()
      self._press_south()
      self.gear = GEAR_D
      self._healthy()
      self.safety.set_aol_test_heartbeat(True)
      self.assertEqual(0, self._request(LATERAL), gear)
      self.safety.set_aol_test_heartbeat(False)

  def test_press_with_a_stale_gear_grants_nothing(self):
    self._settle()
    self._healthy(gear=False)
    self._healthy(step_us=90_000, gear=False)
    self._press_south(gear=False)
    self._healthy()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(0, self._request(LATERAL))

  def test_host_request_only_narrows(self):
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(0, self._request(0))
    self.assertEqual(0, self._request(LONGITUDINAL))
    self.assertEqual(LATERAL, self._request(LATERAL | LONGITUDINAL))

  def test_unclaimed_grant_lapses(self):
    self._settle()
    self._press_south()
    for _ in range(55):  # 1.1 s without a host lateral request
      self._healthy()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(0, self._request(LATERAL))

  def test_grant_waits_for_the_host_within_the_claim_window(self):
    self._settle()
    self._press_south()
    for _ in range(40):  # 0.8 s
      self._healthy()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    for _ in range(100):  # claimed: no longer bound by the window
      self._healthy()
      self.assertEqual(LATERAL, self._request(LATERAL))

  def test_only_in_a_forward_gear(self):
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    for gear in (GEAR_P, GEAR_R, GEAR_N):
      self.gear = gear
      self._healthy()
      self.assertEqual(0, self._request(LATERAL), gear)
    for gear in (GEAR_D, GEAR_E, GEAR_S):
      self.gear = gear
      self._healthy()
      self.assertEqual(LATERAL, self._request(LATERAL), gear)

  def test_stale_gear_withholds_without_ending_the_session(self):
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    self._healthy(gear=False)
    self._healthy(step_us=90_000, gear=False)
    self.assertEqual(0, self._request(LATERAL))
    self._healthy()
    self.assertEqual(LATERAL, self._request(LATERAL))

  def test_engagement_grants_a_session_that_outlives_the_cruise(self):
    self._settle()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(0, self._request(LATERAL))
    self._engage()
    self.assertTrue(self.safety.get_controls_allowed())
    self.assertEqual(LATERAL, self._request(LATERAL))
    # brake or North: the ACC drops to Standby, steering stays
    self._engage(False)
    self.assertFalse(self.safety.get_controls_allowed())
    self.assertEqual(LATERAL, self._request(LATERAL))

  def test_engagement_without_a_host_lateral_request_grants_nothing_after(self):
    self._settle()
    self.safety.set_aol_test_heartbeat(True)
    self._engage()
    self.assertEqual(0, self._request(0))
    self._engage(False)
    self.assertEqual(0, self._request(LATERAL))

  def test_session_ends_when_the_heartbeat_drops(self):
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    self.safety.set_aol_test_heartbeat(False)
    self.assertEqual(0, self._request(LATERAL))
    self.safety.set_aol_test_heartbeat(True)
    self._healthy()
    self.assertEqual(0, self._request(LATERAL))
    # a new gesture starts a new session
    self.safety.set_aol_test_heartbeat(False)
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))

  def test_session_ends_when_the_request_stops(self):
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    for _ in range(16):  # 320 ms without a host request
      self._healthy()
    self.assertEqual(0, self.safety.aol_get_permission_mask())
    self.assertEqual(0, self._request(LATERAL))

  def test_paused_lateral_keeps_the_session(self):
    # the host pauses steering (request 0, heartbeat kept): the session stays for the resume
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    for _ in range(20):
      self._healthy()
      self.assertEqual(0, self._request(0))
    self.assertEqual(LATERAL, self._request(LATERAL))

  def test_press_while_granted_does_not_end_it(self):
    # the host owns turning it off: it stops asking, and the session ends with its heartbeat
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    self._press_south()
    self.assertEqual(LATERAL, self._request(LATERAL))

  def test_unhealthy_rx_ends_the_session(self):
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL))
    self._advance(250_000)  # every RX stale
    self.assertEqual(0, self._request(LATERAL))
    self._healthy()
    self.assertEqual(0, self._request(LATERAL))

  def test_steering_uses_the_lateral_axis(self):
    self._settle()
    self.safety.set_aol_test_heartbeat(True)
    self._request(LATERAL)
    self.assertFalse(self._lat_tx())
    self.assertTrue(self._lat_tx(False))
    self._press_south()
    self.assertEqual(LATERAL, self._request(LATERAL))
    self.assertTrue(self._lat_tx())
    # without the host's lateral request, no steering even with the session granted
    self._request(0)
    self.assertFalse(self._lat_tx())

  def test_steering_needs_the_lateral_axis_while_engaged(self):
    self._settle()
    self.safety.set_aol_test_heartbeat(True)
    self._engage()
    self._request(0)
    self.assertFalse(self._lat_tx())
    self._request(LATERAL)
    self.assertTrue(self._lat_tx())

  def test_stock_longitudinal_axis_sends_nothing(self):
    # The longitudinal axis follows the engagement, as on the other stock-ACC ports; without openpilot
    # longitudinal 0x121 isn't in the TX list, so the axis grants no accel frame
    self._settle()
    self.safety.set_aol_test_heartbeat(True)
    self._engage()
    self.assertEqual(LATERAL | LONGITUDINAL, self._request(LATERAL | LONGITUDINAL))
    accel = bytearray(8)
    accel[2], accel[3] = 0x90, 0x05
    self.assertFalse(self.safety.safety_tx_hook(_pkt(0x121, 0, accel)))


class TestFiskerAolLongitudinal(TestFiskerAol):
  param = SECOC | LONG

  def test_longitudinal_needs_the_engagement(self):
    self._settle()
    self._press_south()
    self.safety.set_aol_test_heartbeat(True)
    self.assertEqual(LATERAL, self._request(LATERAL | LONGITUDINAL))
    self._engage()
    self.assertEqual(LATERAL | LONGITUDINAL, self._request(LATERAL | LONGITUDINAL))
    self._engage(False)
    self.assertEqual(LATERAL, self._request(LATERAL | LONGITUDINAL))

  def test_stock_longitudinal_axis_sends_nothing(self):
    pass  # 0x121 is in the TX list with openpilot longitudinal


class TestFiskerAolNotMarked(FiskerSafetyTestCase):
  """Without card's AOL mark, the mode registers no policy and steering keeps the ordinary engagement."""

  def setUp(self):
    self.safety = libsafety_py.libsafety
    self.safety.set_alternative_experience(0)
    self.assertEqual(0, self.safety.set_safety_hooks(CarParams.SafetyModel.fisker, SECOC))
    self.safety.init_tests()
    self.safety.set_timer(1_000_000)

  def test_no_policy(self):
    self.safety.set_aol_test_heartbeat(True)
    self.safety.aol_set_host_request(LATERAL)
    self.assertEqual(0, self.safety.aol_get_permission_mask())
    self.assertEqual(0, self.safety.aol_get_request_mask())
    self.safety.set_aol_test_heartbeat(False)

  def test_steering_follows_controls_allowed(self):
    d = bytearray(8)
    d[3] = 1 << 6
    self.safety.set_controls_allowed(False)
    self.assertFalse(self.safety.safety_tx_hook(_pkt(0x1C0, 0, d)))
    self.safety.set_controls_allowed(True)
    self.assertTrue(self.safety.safety_tx_hook(_pkt(0x1C0, 0, d)))

  def test_other_alternative_experiences_register_nothing(self):
    for mode in (1, 2, 16, 33, 48):
      self.safety.set_alternative_experience(mode)
      self.assertEqual(0, self.safety.set_safety_hooks(CarParams.SafetyModel.fisker, SECOC))
      self.safety.set_aol_test_heartbeat(True)
      self.safety.aol_set_host_request(LATERAL)
      self.assertEqual(0, self.safety.aol_get_permission_mask(), mode)
      self.safety.set_aol_test_heartbeat(False)
    self.safety.set_alternative_experience(0)


if __name__ == "__main__":
  unittest.main()
