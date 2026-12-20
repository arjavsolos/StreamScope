SIM = verilator
TOPLEVEL_LANG = verilog
TOPLEVEL = axis_register
MODULE = test_axis_register
VERILOG_SOURCES = $(CURDIR)/axis_register.v
COMPILE_ARGS += --trace -GDATA_WIDTH=32 -GID_ENABLE=1 -GDEST_ENABLE=1 -GREG_TYPE=2
SIM_ARGS += --trace
export RANDOM_SEED = 413
export COCOTB_LOG_LEVEL = WARNING
include $(shell cocotb-config --makefiles)/Makefile.sim
