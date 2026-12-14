# StarPilot for the Fisker Ocean

The `Fisker` branch carries the community Fisker Ocean port from the sunnypilot `fisker` branches
(see [CREDITS.md](CREDITS.md#fisker-ocean)), adapted to StarPilot.

**Status: not yet driven on this branch.** The Fisker car, safety and settings tests pass and the panda firmware
builds, but nothing here has run on a car. Treat the first drives as bring-up drives and keep your hands on the wheel.

## What's in it

| Area | Where | Notes |
| --- | --- | --- |
| Car port | `opendbc_repo/opendbc/car/fisker/` | `FISKER_OCEAN`: angle steering, SecOC candidate handover, ICC_0x52A/0x35B relays, MRR radar tracks on bus 1, BSM, ADASIS route turns (parsed, not yet used) |
| DBCs | `opendbc_repo/opendbc/dbc/fisker_ocean_{adas,mrr}.dbc` | |
| Panda safety | `opendbc_repo/opendbc/safety/modes/fisker.h` | `SAFETY_FISKER` = **41** here (39 is `teslaPreap` in StarPilot). Uses the new `fwd_modify` hook |
| Always On Lateral | `openpilot/starpilot/car/fisker/aol.py`, `opendbc_repo/opendbc/safety/modes/fisker_aol.h`, `openpilot/starpilot/car/fisker/aol_policy.h` | Host adapter, panda policy, and the profile compiled into the rebuilt `pandad` |
| Panda firmware | `panda/board/drivers/fdcan.h`, `panda/board/obj/*.bin.signed` | `fwd_modify` in the CAN FD forward path, rebuilt for every firmware variant |
| Ignition | `opendbc_repo/opendbc/safety/ignition.h` | CAN ignition from `BCM_0x333.BCM_PwrMod == Run`, harness line ignored on a Fisker's bus |
| Settings | `opendbc_repo/opendbc/car/fisker/settings.py`, `openpilot/starpilot/car/fisker/` | Params into `CarParams.flags` and the safety param at car start |
| SecOC key | `openpilot/selfdrive/car/card.py` | Uses the stored `SecOCKey`; with none, reads it once from the ADAS radar over UDS and saves it |

## How it drives

StarPilot has no MADS, so engagement is StarPilot's:

- **Engage:** RiBtnNorth or RiBtnEast brings the car's ACC up. When cruise engages, StarPilot engages with steering
  and the car's own ACC keeps longitudinal. The sunnypilot split (North = ACC only, East = ACC + steering) is not
  carried over: both buttons do the same.
- **East while engaged** is "all off": panda hands it to the ADAS as North, which cancels ACC and StarPilot with it.
- **RiBtnSouth:** a short press is still the car's follow distance (panda replays it after release). A long press is
  StarPilot's LKAS button.
- **Cars without ACC coded:** turn on *Basic Cruise Engages*. The VCU's basic cruise then engages StarPilot; it
  holds the set speed and won't slow for traffic.
- While StarPilot isn't steering, the OEM lane keeping passes through untouched.

## Always On Lateral

*Always On Lateral* (StarPilot's setting, on by default) keeps steering on without the cruise. The Ocean has no
lane-keeping switch, and an Ocean without ACC coded has no ACC main, so steering doesn't follow a main switch. You arm
it, the way sunnypilot's MADS worked:

- **RiBtnSouth long press** turns steering on, with or without the ACC (an Ocean without ACC coded included), and the
  next long press turns it off. With the ACC engaged, a long press pauses steering until the next one.
- **Engaging the ACC** (North, East or the left roller) turns steering on too, and it stays on once the ACC ends:
  braking or North cancels only the ACC.
- **East while engaged** is still "all off": it cancels the ACC and turns steering off.
- Steering only runs in D, E or S. R, P or N pause it, and it picks up again back in a forward gear.
- In Wheel Controls only the LKAS button is offered: North and East are the car's ACC buttons, the car keeps South's
  short press for its time gap, and there's no cancel button.

The panda enforces it (`fisker_aol.h`): it grants a steering session only for a South long press it saw itself, or a
cruise engagement while StarPilot steers, and only in a fresh forward gear. A press StarPilot doesn't claim within a
second lapses, and a session ends when StarPilot stops asking (heartbeat or request lost), on bad CAN or a relay fault.
StarPilot's request can only narrow what the panda grants. So anything that drops the session (bad CAN, a process or
communication fault, the panda restarting) turns steering off for good: long-press South again. A pause (brake below
the pause speed, R/P/N, a South long press while the ACC is engaged) keeps it.

AOL needs this branch's rebuilt `pandad` and panda firmware. The device flashes the panda on the first start after the
update.

## Settings (Vehicle settings, parked, apply at the next start)

| Setting | Param | Default |
| --- | --- | --- |
| Basic Cruise Engages | `FiskerBasicCruise` | off |
| ACC Speed Limit Auto Set | `FiskerACCAutoSpeed` | on |
| ACC Terrain Mode | `FiskerACCTerrain` | off |
| Speed Limit Signs Follow Country | `FiskerAdasAuto` | on |
| LCA/TJA Steering Request (experimental) | `FiskerLateralType` | off (LKA) |

Params only (no UI row yet): `FiskerOverrideTorque` (takeover torque in Nm, 1.5 to 6.5, default 2.0, applied live;
6.5 leaves it to the EPS), and the manual ADASIS META values used when *Follow Country* is off:
`FiskerSpeedLimitUnit` (0 dash, 1 mph, 2 km/h, 3 the ICC's), `FiskerTrafficSide` (0 the ICC's, 1 left, 2 right),
`FiskerCountryCode` (ISO 3166-1 numeric, 0 = the ICC's). *Follow Country* reads StarPilot's `LastGPSPosition`.

## SecOC key

A key from sunnypilot is already in `/data/params/d/SecOCKey` and carries over. Otherwise the first onroad start
tries the UDS read. Look for `Fisker SecOC key verified against GW sync MAC` in the logs before expecting steering:
with a wrong key the port never steers.

## Not ported

- Web HUD / Oceanfront View bridge and its live CAN-override editor (`FiskerCanOverrides`)
- Phone remote-control steering
- Route turns from the head unit's navigation, stop assist (the car-side code is present but idle), and their alerts
- The `steeringYielded` and `takeoverHeld` alerts (the port still computes both)
- `debug_fisker_*` scripts

## First drive checklist

1. The device goes onroad with the car on and offroad with it off.
2. `carParams.carFingerprint == FISKER_OCEAN`, `safetyModel == fisker`, no `controlsMismatch` or `canError`.
3. The SecOC key is verified (above).
4. Engage on cruise, at low speed on a straight road. Watch for "ADAS error" on the cluster.
5. With Always On Lateral off: disengage with the brake, then with North and East. The OEM lane keeping comes back
   with no cluster fault.
6. With Always On Lateral on, at low speed on a straight road: a South long press steers without the cruise, and the
   next one hands back to the OEM lane keeping with no cluster fault. Engage the ACC, then brake: steering stays.
   East while engaged turns everything off. Shift to R and back to D: steering pauses, then resumes.

## Developer notes

- Safety param (one 16 bits in StarPilot): bit 0 long, 1 SecOC, 2 stop assist, 3 VCU basic cruise, bits 4-5 sign
  unit, 6-7 traffic side, 8-15 country as an index into `FISKER_META_COUNTRIES` (mirrored in `fisker.h`).
- The panda firmware in `panda/board/obj` was rebuilt with Ubuntu's `arm-none-eabi-gcc` 13.2.1 and the debug cert,
  like the tree's other builds. Rebuild after any change under `opendbc_repo/opendbc/safety` or `panda/board`.
- `openpilot/common/libparams_c.so` and `libcommon.a` were rebuilt for aarch64 (Ubuntu clang 18.1.3, GCC 13
  libstdc++, the same toolchain as the shipped build) for the new `Fisker*` keys in `params_keys.h`.
- `openpilot/selfdrive/pandad/pandad` and `pandad.o` were rebuilt for aarch64 to add `FISKER_AOL_PROFILE`:
  `pandad.cc` compiled with Ubuntu clang 18.1.3 (`--target=aarch64-linux-gnu`, SConstruct's device flags), then
  linked against the tree's `main.o`, `panda_safety.o`, `libpanda.a`, `libcommon.a`, `libsocketmaster.a`,
  `libmsgq.a`, the `comma-deps-capnproto` 1.0.1 and `comma-deps-json11` aarch64 wheels, and the system libusb.
  The unmodified `pandad.cc` compiles to the same code as the shipped `pandad.o` with this toolchain, and the new
  binary needs the same libraries and symbol versions as the shipped one.
- The AOL profile accepts every safety param the Fisker settings make. `fisker_aol_param` (`aol_policy.h`) and
  `native_param_supported` (`aol.py`) must stay in step with `FiskerSafetyFlags`/`FiskerSafetyMeta`.
- Tests: `opendbc/car/fisker/tests`, `opendbc/safety/tests/test_fisker*.py` (AOL: `test_fisker_aol.py`),
  `test_car_interfaces -k FISKER`, `openpilot/starpilot/car/fisker/tests` (AOL: `test_aol.py`),
  `openpilot/starpilot/aol/tests`, and `openpilot/selfdrive/pandad/tests/test_aol_protocol.cc`.
