@echo off
setlocal

set PROFILE=demo2
set ENVIRONMENT=live
set OUTPUT_DIR=results\paper_demo2_opposite_band_midstop_1_6_4_0

py trading\paper_trade_ig.py ^
  --environment %ENVIRONMENT% ^
  --profile %PROFILE% ^
  --strategy-variant opposite_band_midstop ^
  --kc-multiplier 1.6 ^
  --entry-offset-points 4.0 ^
  --output-dir %OUTPUT_DIR%

endlocal
