from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


PHASE_WIDTH = 8
PWM_WIDTH = PHASE_WIDTH - 1
PWM_PERIOD = 1 << PWM_WIDTH
DIVIDER_BITS = 10
DIVIDER_MAX = (1 << DIVIDER_BITS) - 1
MSB_MASK = 1 << (PHASE_WIDTH - 1)


def triangle(phase: int) -> int:
    if phase & MSB_MASK:
        return (~phase) & ((1 << PWM_WIDTH) - 1)
    return phase & ((1 << PWM_WIDTH) - 1)


@dataclass
class State:
    div_cnt: int = 0
    phase0: int = 0
    phase2: int = 0
    pwm_cnt: int = 0
    led0: int = 0
    led1: int = 0
    led2: int = 0


def step(state: State) -> bool:
    phase_tick = state.div_cnt == DIVIDER_MAX
    brightness0 = triangle(state.phase0)
    brightness1 = triangle(state.phase0 ^ MSB_MASK)
    brightness2 = triangle(state.phase2)

    state.led0 = int(state.pwm_cnt < brightness0)
    state.led1 = int(state.pwm_cnt < brightness1)
    state.led2 = int(state.pwm_cnt < brightness2)

    state.div_cnt = (state.div_cnt + 1) & DIVIDER_MAX
    state.pwm_cnt = (state.pwm_cnt + 1) & ((1 << PWM_WIDTH) - 1)

    if phase_tick:
        state.phase0 = (state.phase0 + 1) & 0xFF
        state.phase2 = (state.phase2 + 3) & 0xFF

    return phase_tick


def capture_window(state: State) -> tuple[int, int, int]:
    probe = State(
        div_cnt=state.div_cnt,
        phase0=state.phase0,
        phase2=state.phase2,
        pwm_cnt=state.pwm_cnt,
        led0=state.led0,
        led1=state.led1,
        led2=state.led2,
    )
    duty0 = duty1 = duty2 = 0
    brightness0 = triangle(probe.phase0)
    brightness1 = triangle(probe.phase0 ^ MSB_MASK)
    brightness2 = triangle(probe.phase2)
    for _ in range(PWM_PERIOD):
        step(probe)
        duty0 += probe.led0
        duty1 += probe.led1
        duty2 += probe.led2
    assert duty0 == brightness0, (duty0, brightness0)
    assert duty1 == brightness1, (duty1, brightness1)
    assert duty2 == brightness2, (duty2, brightness2)
    assert brightness0 + brightness1 == (1 << PWM_WIDTH) - 1, (brightness0, brightness1)
    return brightness0, brightness1, brightness2


def main() -> int:
    state = State()
    out_lines = []

    checkpoints = [0, 64, 127]
    phase_steps = [0, 64, 63]

    for checkpoint, steps in zip(checkpoints, phase_steps, strict=True):
        for _ in range(steps * (1 << DIVIDER_BITS)):
            step(state)
        b0, b1, b2 = capture_window(state)
        out_lines.append(
            f"CHECKPOINT {checkpoint:3d} phase0={state.phase0:3d} phase2={state.phase2:3d} "
            f"brightness0={b0:3d} brightness1={b1:3d} brightness2={b2:3d}"
        )

    report_path = Path(__file__).with_name("reference_sim_report.txt")
    report_path.write_text("\n".join(out_lines + ["BREATHING_LED_REF_SIM_PASS"]) + "\n", encoding="utf-8")
    print(report_path)
    print("\n".join(out_lines))
    print("BREATHING_LED_REF_SIM_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
