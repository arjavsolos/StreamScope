// Random bus master with an independent model of the two configuration words.
// This test knows the wrapper's single-outstanding, one-edge commit policy.
#include <random>
static void stress_bus() {
    std::mt19937 rng(0x5c0f3);
    uint32_t cfg[2]={};
    bool have_a=false, have_d=false, pending_r=false, pending_b=false;
    uint32_t addr=0, data=0, strobe=0, expect_r=0, error_r=0, error_b=0;
    unsigned concurrent=0, late_address=0, late_data=0, reads=0, writes=0;
    const unsigned addresses[]={44,48,44,48,48,44,40,47,252};
    const auto choose=[&](){return addresses[rng()%9];};
    for (unsigned cycle=0;cycle<50000;cycle++) {
        if (cycle%613==0) {
            dut.reset_n=0;
            dut.arvalid=dut.wvalid=dut.awvalid=0;
            tick();
            dut.reset_n=1;
            cfg[0]=cfg[1]=0;
            have_a=have_d=pending_r=pending_b=false;
        }
        if (!dut.arvalid && rng()%3) { dut.arvalid=1; dut.araddr=choose(); }
        if (!dut.awvalid && rng()%3) { dut.awvalid=1; dut.awaddr=choose(); }
        if (!dut.wvalid && rng()%3) {
            dut.wvalid=1; dut.wdata=rng(); dut.wstrb=rng()%16;
        }
        dut.bready=rng()%2; dut.rready=rng()%2;
        dut.eval();
        REQUIRE(dut.bvalid==pending_b && dut.rvalid==pending_r);
        if (pending_r) REQUIRE(dut.rdata==expect_r && dut.rresp==error_r);
        if (pending_b) REQUIRE(dut.bresp==error_b);
        REQUIRE(dut.arready==!pending_r);
        REQUIRE(dut.awready==(!have_a && !pending_b));
        REQUIRE(dut.wready==(!have_d && !pending_b));
        const bool ra=dut.arvalid && dut.arready;
        const bool wa=dut.awvalid && dut.awready;
        const bool wd=dut.wvalid && dut.wready;
        if (pending_r && dut.rready) { pending_r=false; reads++; }
        if (pending_b && dut.bready) { pending_b=false; writes++; }
        if (ra) {
            expect_r=0; error_r=0;
            if (dut.araddr==40) expect_r=0x203;
            else if (dut.araddr==44 || dut.araddr==48) expect_r=cfg[dut.araddr==48];
            else error_r=2;
            pending_r=true;
        }
        if (have_a && have_d) {
            if (ra && dut.araddr==addr) concurrent++;
            error_b=0;
            if (addr==44 || addr==48) {
                auto &target=cfg[addr==48];
                for (unsigned lane=0; lane<2; lane++) {
                    const uint32_t mask=255u<<(lane*8);
                    if (strobe&(1u<<lane)) target=(target&~mask)|(data&mask);
                }
            } else error_b=2;
            pending_b=true; have_a=have_d=false;
        }
        if (wa && have_d) late_address++;
        if (wd && have_a) late_data++;
        if (wa) { addr=dut.awaddr; have_a=true; }
        if (wd) { data=dut.wdata; strobe=dut.wstrb; have_d=true; }
        tick();
        if (ra) dut.arvalid=0;
        if (wa) dut.awvalid=0;
        if (wd) dut.wvalid=0;
    }
    REQUIRE(concurrent>100 && late_address>100 && late_data>100);
    REQUIRE(reads>10000 && writes>7000);
    std::printf("PASS bus stress: %u reads, %u writes, %u same-address collisions\n",
        reads,writes,concurrent);
}
