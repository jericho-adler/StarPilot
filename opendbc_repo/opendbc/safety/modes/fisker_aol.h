#pragma once

// Fisker Ocean Always On Lateral. The Ocean has no lane-keeping switch, and an Ocean without ACC coded
// has no ACC main either, so the car-side grant is the driver's own: a long press of MFS_RiBtnSouth
// (the gesture sunnypilot's MADS used), or an ordinary cruise engagement while the host steers. Either
// grants one lateral session. The host's request only narrows it, and the session ends once the host
// lets go (heartbeat or request lost), on unhealthy or invalid CAN, or a relay malfunction. A gesture's
// grant lapses unless the host asks for lateral within FISKER_AOL_CLAIM_US. Steering also needs a fresh
// forward gear (VCU_0x214 D/E/S, read on its way to the ADAS). Card marks the profile with
// alternative_experience 32; openpilot/starpilot/car/fisker/aol.py is the host side.

#define FISKER_AOL_GEAR_MAX_AGE_US 100000U   // VCU_0x214 is 100 Hz
#define FISKER_AOL_CLAIM_US 1000000U         // pandad writes the host's request at 10 Hz, after a first zero request
#define FISKER_MFS_SOUTH_LONG 2U             // MFS_RiBtnSouth Long_Press

static bool fisker_aol_enabled = false;
static bool fisker_aol_latch = false;         // the car-side grant
static bool fisker_aol_claimed = false;       // the host has asked for lateral under this grant
static uint32_t fisker_aol_grant_ts = 0U;
static bool fisker_aol_buttons_seen = false;  // South seen not long-pressed: a press held at init is no gesture
static bool fisker_aol_south_prev = false;
static bool fisker_aol_drive = false;
static bool fisker_aol_gear_seen = false;
static uint32_t fisker_aol_gear_ts = 0U;

static void fisker_aol_clear(void) {
  fisker_aol_latch = false;
  fisker_aol_claimed = false;
  fisker_aol_grant_ts = 0U;
}

static void fisker_aol_rx_invalid(void) {
  fisker_aol_clear();
  fisker_aol_buttons_seen = false;
  fisker_aol_south_prev = false;
}

static void fisker_aol_reset(void) {
  fisker_aol_rx_invalid();
  fisker_aol_drive = false;
  fisker_aol_gear_seen = false;
  fisker_aol_gear_ts = 0U;
}

static uint8_t fisker_aol_request(void) {
  const uint32_t now = microsecond_timer_get();
  const bool request_fresh = safety_get_ts_elapsed(now, aol_host_request_ts) <= AOL_HOST_REQUEST_TIMEOUT_US;
  const bool claim_expired = fisker_aol_latch && !fisker_aol_claimed &&
    (safety_get_ts_elapsed(now, fisker_aol_grant_ts) > FISKER_AOL_CLAIM_US);
  uint8_t request = 0U;
  if (relay_malfunction || safety_rx_checks_invalid || !aol_rx_healthy() || claim_expired ||
      (fisker_aol_claimed && (!heartbeat_engaged || !request_fresh))) {
    fisker_aol_clear();
  } else if (heartbeat_engaged && request_fresh) {
    const bool lateral = (aol_host_axis_mask & 1U) != 0U;
    // An ordinary engagement grants the session it steers in, so steering can stay once the cruise ends
    if (lateral && controls_allowed) {
      fisker_aol_latch = true;
    }
    if (lateral && fisker_aol_latch) {
      fisker_aol_claimed = true;
    }
    request = aol_host_axis_mask;
  } else {
    // No host session: a fresh gesture waits for the host's first request
  }
  return request;
}

static bool fisker_aol_drive_current(void) {
  return fisker_aol_gear_seen && fisker_aol_drive &&
    (safety_get_ts_elapsed(microsecond_timer_get(), fisker_aol_gear_ts) <= FISKER_AOL_GEAR_MAX_AGE_US);
}

static uint8_t fisker_aol_permission(void) {
  const uint8_t request = fisker_aol_request();
  uint8_t permission = 0U;
  if (fisker_aol_drive_current() && (fisker_aol_latch || controls_allowed)) {
    permission = request & 1U;
  }
  // Longitudinal (alpha long only) keeps the ordinary engagement, as before AOL
  if (controls_allowed) {
    permission |= request & 2U;
  }
  return permission;
}

// MFS_0x514 (bus 0, an rx check): a fresh long press of South in a forward gear grants a session. Out of one the
// host couldn't claim it in time anyway; the host ignores that press too, so the two never disagree.
static void fisker_aol_observe_buttons(const CANPacket_t *msg) {
  if (fisker_aol_enabled) {
    const bool south_long = (msg->data[4] & 0x03U) == FISKER_MFS_SOUTH_LONG;  // MFS_RiBtnSouth 33|2
    if (!fisker_aol_buttons_seen) {
      fisker_aol_buttons_seen = !south_long;
    } else if (south_long && !fisker_aol_south_prev && !fisker_aol_latch && fisker_aol_drive_current()) {
      fisker_aol_latch = true;
      fisker_aol_claimed = false;
      fisker_aol_grant_ts = microsecond_timer_get();
    } else {
      // A held press, a press out of a forward gear, or a press while a session is granted (the host owns
      // turning it off)
    }
    fisker_aol_south_prev = south_long;
  }
}

// VCU_0x214 (bus 0 -> ADAS, seen in fisker_fwd_modify): VCU_GearSig 27|4, 4=D 6=E 7=S
static void fisker_aol_observe_gear(const CANPacket_t *msg) {
  if (fisker_aol_enabled) {
    fisker_aol_gear_seen = GET_LEN(msg) == 16U;
    if (fisker_aol_gear_seen) {
      const uint8_t gear = msg->data[3] & 0x0FU;
      fisker_aol_gear_ts = microsecond_timer_get();
      fisker_aol_drive = (gear == 4U) || (gear == 6U) || (gear == 7U);
    }
  }
}
