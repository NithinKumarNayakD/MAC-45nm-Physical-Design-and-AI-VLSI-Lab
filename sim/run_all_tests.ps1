# Verilog Simulation Runner (Icarus Verilog)
Write-Host "=== Running Exact MAC Simulation ===" -ForegroundColor Cyan
iverilog -o sim\exact_sim.vvp rtl\exact\*.v sim\exact\h_mac_tb.v
vvp sim\exact_sim.vvp

Write-Host "`n=== Running Approximate MAC Simulation ===" -ForegroundColor Cyan
iverilog -o sim\approx_sim.vvp rtl\approx\*.v rtl\exact\*.v sim\approx\h_mac_approx_tb.v
vvp sim\approx_sim.vvp

Write-Host "`n=== Running Approximate Error Analysis ===" -ForegroundColor Cyan
iverilog -o sim\error_sim.vvp rtl\approx\*.v rtl\exact\*.v sim\approx\h_mac_error_tb.v
vvp sim\error_sim.vvp
