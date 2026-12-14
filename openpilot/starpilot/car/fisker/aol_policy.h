#pragma once

#include "openpilot/selfdrive/pandad/aol_protocol.h"

// Every safety param the Fisker settings make (opendbc/car/fisker/values.py FiskerSafetyFlags, FiskerSafetyMeta):
// SecOC on, not openpilot longitudinal and stop assist together, a traffic side 0-2, a country index 0-234.
// openpilot/starpilot/car/fisker/aol.py native_param_supported mirrors it.
inline bool fisker_aol_param(uint16_t param) {
  const bool secoc = (param & 0x2U) != 0U;
  const bool long_and_stop = (param & 0x5U) == 0x5U;
  const bool side_valid = ((param >> 6) & 0x3U) != 0x3U;
  const bool country_valid = (param >> 8) <= 234U;
  return secoc && !long_and_stop && side_valid && country_valid;
}

inline constexpr AolSafetyProfile FISKER_AOL_PROFILE{41U, fisker_aol_param, true};
