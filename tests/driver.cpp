#include "Vaxis_monitor_axil.h"
#include "../sw/telemetry.h"
#include <cstdlib>
#include <chrono>
#include <thread>
#include <cstring>
#include <cstdio>
#define REQUIRE(test) do { if (!(test)) { std::fprintf(stderr,"failed line %d\n",__LINE__); std::exit(1); } } while(0)
static Vaxis_monitor_axil dut;
static int fail_at = -1;
static void tick() {
    dut.clk=0; dut.eval();
    dut.clk=1; dut.eval();
    dut.clk=0; dut.eval();
}
static bool read32(void*, uint32_t addr, uint32_t *value) {
    if ((int)addr==fail_at) return false;
    REQUIRE(dut.arready);
    dut.araddr=addr; dut.arvalid=1; tick(); dut.arvalid=0;
    REQUIRE(dut.rvalid && !dut.rresp);
    *value=dut.rdata;
    dut.rready=1; tick(); dut.rready=0;
    return true;
}
static bool write32(void*, uint32_t addr, uint32_t data) {
    REQUIRE(dut.awready && dut.wready);
    dut.awaddr=addr; dut.wdata=data; dut.wstrb=15;
    dut.awvalid=1; dut.wvalid=1; tick();
    dut.awvalid=0; dut.wvalid=0; tick();
    REQUIRE(dut.bvalid && !dut.bresp);
    dut.bready=1; tick(); dut.bready=0;
    return true;
}
// Deterministic packet traffic. Inject one anomaly in selected measurement windows.
static void simulate(FILE *log, const ss_bus *bus, unsigned windows) {
    REQUIRE(ss_set_stall_limit(bus, 8));
    REQUIRE(ss_set_packet_length(bus, 16));
    for (unsigned w=0; w<windows; ++w) {
        REQUIRE(write32(nullptr,0,2));
        unsigned event=w%12;
        unsigned stalled=0;
        for (unsigned beat=0; beat<128; ++beat) {
            dut.tvalid=1;
            dut.tkeep=15;
            dut.tlast=beat%16==15;
            dut.tdata=w*128+beat;
            unsigned wait=(beat*11+w*7)%(1+w%7);
            if (beat==30 && event==3) wait=10;
            if (beat==30 && event==6) wait=1;
            if (beat==30 && event==9) dut.tlast=1;
            dut.tready=0;
            for (unsigned i=0;i<wait;i++) tick();
            stalled+=wait;
            if (beat==30 && event==6) dut.tdata^=1;
            dut.tready=1;
            tick();
        }
        dut.tvalid=0;
        ss_sample s={};
        REQUIRE(ss_capture(bus,false,&s));
        REQUIRE(s.beats==128 && s.bytes==512 && s.stalls==stalled);
        REQUIRE(s.timed_out==(event==3));
        REQUIRE(s.fault==(event==6 ? SS_DATA_CHANGED : 0));
        REQUIRE(s.frame_error==(event==9 ? 1 : 0));
        REQUIRE(ss_emit(log,&s) && std::fflush(log)==0);
        if (windows>12) std::this_thread::sleep_for(std::chrono::milliseconds(1200));
    }
}

#include "bus_stress.h"
int main(int argc, char **argv) {
    ss_bus bus={nullptr, read32, write32};
    ss_sample s={};
    dut.reset_n=0; dut.tvalid=0; dut.tready=0; dut.tlast=0;
    dut.arvalid=dut.awvalid=dut.wvalid=dut.rready=dut.bready=0;
    tick(); dut.reset_n=1;
    if (argc==2) {
        const bool quick=std::strcmp(argv[1],"--quick")==0;
        REQUIRE(quick || std::strcmp(argv[1],"--live")==0);
        FILE *demo=std::fopen(quick ? "build/quick.jsonl" : "build/live.jsonl","w");
        REQUIRE(demo);
        simulate(demo,&bus,quick ? 12 : 60);
        REQUIRE(std::fclose(demo)==0);
        dut.final();
        return 0;
    }
    FILE *log=std::fopen("build/snapshots.jsonl","w");
    REQUIRE(log);
    REQUIRE(!ss_read_snapshot(&bus,&s));
    REQUIRE(write32(nullptr,0,2));
    dut.tvalid=1; dut.tkeep=15; dut.tdata=40; tick();
    dut.tdata=41; dut.tready=1; tick();
    dut.tkeep=3; dut.tlast=1; tick(); dut.tvalid=0;
    REQUIRE(dut.fault_irq && ss_capture(&bus,false,&s) && dut.fault_irq);
    REQUIRE(s.cycles==5 && s.beats==2 && s.bytes==6 && s.packets==1);
    REQUIRE(s.fault==SS_DATA_CHANGED && s.first_cycle==3 && !s.saturated);
    REQUIRE(s.stalls==1 && s.longest_stall==1);
    REQUIRE(ss_emit(log,&s));
    fail_at=0x24;
    REQUIRE(!ss_capture(&bus,true,&s) && !dut.fault_irq && s.cycles==5);
    fail_at=-1;
    REQUIRE(ss_read_snapshot(&bus,&s) && s.cycles>5 && s.fault==SS_DATA_CHANGED);
    REQUIRE(ss_capture(&bus,false,&s) && s.fault==0 && s.beats==0);
    REQUIRE(ss_emit(log,&s));
    REQUIRE(ss_set_stall_limit(&bus, 1));
    dut.tvalid=1; dut.tready=0; tick();
    REQUIRE(dut.fault_irq && ss_capture(&bus,true,&s) && s.timed_out && !s.fault);
    REQUIRE(ss_emit(log,&s));
    dut.tready=1; tick(); dut.tvalid=0;
    REQUIRE(ss_set_stall_limit(&bus,0) && ss_capture(&bus,true,&s));
    REQUIRE(ss_set_packet_length(&bus,2));
    dut.tvalid=1; dut.tlast=1; tick(); dut.tvalid=0;
    REQUIRE(ss_capture(&bus,true,&s) && s.frame_error==1 && !s.timed_out);
    REQUIRE(ss_emit(log,&s));
    REQUIRE(std::fclose(log)==0);
    stress_bus();
    dut.final();
    std::puts("PASS C driver against RTL, fault acknowledgement and read recovery");
}
