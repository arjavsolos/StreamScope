module tb_axil;
    bit clk,reset_n,tvalid,tready,tlast,awvalid,wvalid,bready,arvalid,rready;
    bit [31:0] tdata,wdata;
    bit [3:0] tkeep,wstrb;
    bit [7:0] awaddr,araddr;
    wire fault_irq;
    wire awready,wready,bvalid,arready,rvalid;
    wire [1:0] bresp,rresp;
    wire [31:0] rdata;
    axis_monitor_axil dut(.*);
    task automatic tick;
        #5 clk=1; #5 clk=0;
    endtask
    task automatic write_cmd(input [7:0] a,input [31:0] d,input [3:0] s,input integer ordering);
        if (!awready || !wready) $fatal;
        awaddr=a; wdata=d; wstrb=s;
        awvalid=ordering!=2; wvalid=ordering!=1;
        tick();
        if (ordering!=0) begin
            if (awready!=(ordering==2) || wready!=(ordering==1)) $fatal;
            awvalid=!awvalid; wvalid=!wvalid; tick();
        end
        awvalid=0; wvalid=0; awaddr=255; wdata=0; wstrb=0;
        tick();
        repeat (3) begin
            if (!bvalid || awready || wready || bresp!=((a==0 || a==44 || a==48) ? 0 : 2)) $fatal;
            tick();
        end
        bready=1; tick(); bready=0;
        if (bvalid) $fatal;
    endtask
    task automatic check_read(input [7:0] a,input [31:0] d,input [1:0] error_code);
        if (!arready) $fatal;
        araddr=a; arvalid=1; tick(); arvalid=0; araddr=255;
        repeat (3) begin
            if (!rvalid || arready || rdata!==d || rresp!=error_code)
                $fatal(1,"addr %h got %h expected %h",a,rdata,d);
            tick();
        end
        rready=1; tick(); rready=0;
        if (rvalid) $fatal;
    endtask
    initial begin
        tick(); reset_n=1;
        check_read(4,0,0); check_read(40,'h203,0);
        write_cmd(0,2,1,1);
        // Four active edges after clear while the response is held/accepted.
        tvalid=1; tdata=10; tkeep=15; tick(); tick();
        if (fault_irq) $fatal(1,"legal stall raised IRQ");
        tready=1; tdata=11; tick();
        if (!fault_irq) $fatal(1,"missed live data fault");
        tlast=1; tkeep=1; tick();
        tvalid=0;
        write_cmd(0,1,1,0);
        tvalid=1;
        check_read(4,20,0); check_read(8,9,0); check_read(12,5,0);
        check_read(16,1,0); check_read(20,2,0); check_read(24,2,0);
        check_read(28,4,0); check_read(32,7,0); check_read(36,2,0);
        write_cmd(0,1,14,2); check_read(36,2,0);
        write_cmd(8,3,1,1); check_read(8,9,0);
        check_read(3,0,2); check_read(252,0,2);
        if (!fault_irq) $fatal(1,"snapshot or invalid write cleared IRQ");
        write_cmd(0,3,1,2); check_read(28,4,0);
        if (fault_irq) $fatal(1,"capture and clear left IRQ high");
        tvalid=0; write_cmd(0,1,1,0); check_read(28,0,0); check_read(36,9,0);
        tvalid=1; tready=0; tick(); tvalid=0; tick();
        if (!fault_irq) $fatal(1,"missed VALID withdrawal after rearm");
        write_cmd(0,2,1,0);
        if (fault_irq) $fatal(1,"clear failed");
        tvalid=1; tick(); tlast=0; tick();
        if (!fault_irq) $fatal(1,"missed LAST fault");
        awvalid=1; tick(); awvalid=0; reset_n=0; tvalid=0; tick(); reset_n=1;
        check_read(4,0,0);
        if (fault_irq || !awready || !wready) $fatal;
        check_read(44,0,0);
        write_cmd(44,32'h103,3,2); check_read(44,259,0);
        write_cmd(44,0,2,1); check_read(44,3,0);
        write_cmd(44,0,12,0); check_read(44,3,0);
        tvalid=1; tready=0; tick(); tick();
        tready=1; tick(); tready=0; tick(); tick();
        if (fault_irq) $fatal(1,"nonconsecutive stalls");
        tick();
        if (!fault_irq) $fatal(1,"timeout missed");
        tready=1; tick(); tvalid=0;
        write_cmd(44,0,3,1);
        if (!fault_irq) $fatal(1,"config erased pending timeout");
        write_cmd(0,3,1,0); check_read(4,48,0);
        if (fault_irq) $fatal(1,"timeout not cleared");
        tvalid=1; tready=0; repeat(10) tick();
        if (fault_irq) $fatal(1,"disabled timeout");
        reset_n=0; tvalid=0; tick(); reset_n=1;
        check_read(4,0,0);
        // Accepted transfers only. Last on a stalled beat is checked once.
        write_cmd(48,3,3,1); check_read(48,3,0);
        tvalid=1; tready=1; tlast=0; tkeep=15; tick(); tick();
        tready=0; tlast=1; repeat (4) tick();
        if (fault_irq) $fatal(1,"counted stalled LAST");
        tready=1; tick();
        if (fault_irq) $fatal(1,"valid three-beat packet");
        tlast=0; tick(); tick(); tick();
        if (!fault_irq) $fatal(1,"missing LAST");
        tlast=1; tick(); tvalid=0;
        write_cmd(0,3,1,0); check_read(4,144,0);
        tvalid=1; tick(); tvalid=0;
        if (!fault_irq) $fatal(1,"early LAST");
        write_cmd(0,3,1,2); check_read(4,80,0);
        write_cmd(48,0,3,0);
        tvalid=1; repeat(4) tick(); tvalid=0;
        if (fault_irq) $fatal(1,"disabled length check");
        write_cmd(48,1,1,0);
        tvalid=1; tick();
        if (fault_irq) $fatal(1,"single beat packet");
        tlast=0; tick();
        if (!fault_irq) $fatal(1,"single beat missing LAST");
        reset_n=0; tvalid=0; tick(); reset_n=1;
        check_read(48,0,0);
        $display("PASS packet length, timeout, fault IRQ, AXI-Lite snapshots, split writes, strobes, stalls, errors and reset");
        $finish;
    end
endmodule
