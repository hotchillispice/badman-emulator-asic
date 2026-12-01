# OpenSTA on the synthesis-only netlist. Expect huge violations: high-fanout nets are unbuffered
# until placement/resizing. Useful for logic depth, not for sign-off.
foreach corner {slow_1p08V_125C typ_1p20V_25C} {
  puts "=== corner $corner"
  read_liberty $::env(LIBDIR)/sg13cmos5l_stdcell_$corner.lib
  read_verilog $::env(OUT)/badman_ihp.v
  link_design tt_um_badman_emulator
  create_clock -name clk -period 20 [get_ports clk]
  set_input_delay 0 -clock clk [delete_from_list [all_inputs] [get_ports clk]]
  set_output_delay 0 -clock clk [all_outputs]
  set_load 0.01 [all_outputs]
  report_checks -path_delay max -fields {fanout} -digits 2
  report_wns
  report_tns
}
