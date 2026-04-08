# Breathing LED Example

This example is a minimal PL breathing-light demo with 3 LED outputs:

- `led0` and `led1` breathe in opposite directions.
- `led2` uses a different phase step to keep an independent rhythm.

## Files

- `rtl/breathing_led.v` - synthesizable RTL
- `sim/tb_breathing_led.sv` - self-checking SystemVerilog testbench
- `sim/reference_sim.py` - Python reference simulation used when no HDL simulator is available

## Reference Simulation

Run the Python reference model:

```powershell
cd D:\ai_playgraund\vivado_mcp
python .\examples\breathing_led\sim\reference_sim.py
```

Expected result:

- `BREATHING_LED_REF_SIM_PASS`
- `examples\breathing_led\sim\reference_sim_report.txt` is written

## HDL Simulation

If you have Vivado or another HDL simulator installed, compile the RTL and
testbench with your simulator of choice. The testbench is self-checking and
prints `BREATHING_LED_TB_PASS` on success.
