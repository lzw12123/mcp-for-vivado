# fpga-mcp v2.0.0

## Highlights
- Release-ready Windows Vivado MCP flow
- Runnable stdio MCP server entrypoint
- v2 public workflow surface
- Real Vivado validation for simulation, synthesis, implementation, timing/utilization, bitstream download, and ILA flows
- Both pure-RTL ILA route and BD ILA route validated through MCP

## Included
- v1 Vivado MCP surface:
  - open project
  - synthesis
  - implementation
  - timing summary
  - utilization summary
  - generate bitstream
  - download bitstream
  - probe hardware
  - configure debug ILA
  - capture ILA
- v2 public workflow surface:
  - create_workflow
  - get_workflow
  - list_workflows
  - design_block_design
  - design_ip
  - run_simulation
  - confirm_workflow
  - reject_workflow
  - cancel_workflow
  - submit_workflow_input
  - get_workflow_events

## Notes
- This release is scoped to the completed Windows Vivado flow.
- Vitis bare-metal and PetaLinux are not part of v2.0.0.
- Some deeper semantic/provenance fields remain internal or semantic-freeze by design.

## Artifacts
- `fpga_mcp-2.0.0-py3-none-any.whl`
- `fpga_mcp-2.0.0.tar.gz`
- `fpga-mcp-v2.0.0-source.zip`
