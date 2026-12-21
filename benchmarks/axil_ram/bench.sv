`timescale 1ns/1ps
// Independent RAM readback plus optional faults on the observed response bus.
module bench;
    bit clk, rst = 1;
    wire reset_n = !rst;
    always #5 clk = !clk;
    bit [11:0] s_axil_awaddr, s_axil_araddr;
    bit [31:0] s_axil_wdata;
    bit [3:0] s_axil_wstrb;
    bit s_axil_awvalid, s_axil_wvalid, s_axil_bready, s_axil_arvalid, s_axil_rready;
    wire s_axil_awready, s_axil_wready, s_axil_arready;
    wire [2:0] s_axil_awprot = 0, s_axil_arprot = 0;
    wire [1:0] s_axil_bresp, s_axil_rresp;
    wire ram_bvalid, ram_rvalid;
    wire [31:0] ram_rdata;
    bit early, withdraw, corrupt;
    // In the control runs, expose responses only after request acceptance.
    // READY stays low through this delay. Never hide a RAM handshake.
    bit raw, wrote, read_req;
    always @(posedge clk) begin
        if (s_axil_awvalid && s_axil_awready && s_axil_wvalid && s_axil_wready) wrote <= 1;
        if (s_axil_arvalid && s_axil_arready) read_req <= 1;
        if (ram_bvalid && s_axil_bready) begin
            if (!s_axil_bvalid) $fatal(1,"Hidden write response");
            wrote <= 0;
        end
        if (ram_rvalid && s_axil_rready) begin
            if (!s_axil_rvalid) $fatal(1,"Hidden read response");
            read_req <= 0;
        end
    end
    wire s_axil_bvalid = (ram_bvalid && (raw || wrote)) || early;
    wire s_axil_rvalid = ram_rvalid && (raw || read_req) && !withdraw;
    wire [31:0] s_axil_rdata = ram_rdata ^ {31'b0,corrupt};

    axil_ram #(.ADDR_WIDTH(12)) dut (
        .s_axil_bvalid(ram_bvalid), .s_axil_rvalid(ram_rvalid),
        .s_axil_rdata(ram_rdata), .*
    );

    // Independent synchronous check. This bench has at most one request
    // in flight. Sample prior credits before the current handshakes update them.
    int unsigned sample_edge;
    bit aw_seen, w_seen, ar_seen;
    always @(posedge clk) begin
        sample_edge <= sample_edge + 1;
        if (rst) begin
            aw_seen <= 0;
            w_seen <= 0;
            ar_seen <= 0;
        end else begin
            if (s_axil_bvalid && !(aw_seen && w_seen))
                $display("TIMING b %0d", sample_edge+1);
            if (s_axil_rvalid && !ar_seen)
                $display("TIMING r %0d", sample_edge+1);
            if (s_axil_bvalid && s_axil_bready) begin
                aw_seen <= 0;
                w_seen <= 0;
            end
            if (s_axil_rvalid && s_axil_rready) ar_seen <= 0;
            if (s_axil_awvalid && s_axil_awready) aw_seen <= 1;
            if (s_axil_wvalid && s_axil_wready) w_seen <= 1;
            if (s_axil_arvalid && s_axil_arready) ar_seen <= 1;
        end
    end

    initial #50000 $fatal(1,"Timeout");
    initial begin
        raw = $test$plusargs("raw");
        $dumpfile("bus.vcd");
        $dumpvars(0,bench);
        repeat (4) @(negedge clk);
        rst = 0;
        s_axil_bready = 1;
        early = $test$plusargs("early");
        @(negedge clk);
        early = 0;
        for (int i=0; i<32; i++) begin
            s_axil_bready = 0;
            s_axil_awaddr = 12'(i*4);
            s_axil_wdata = 32'hcafe0000 + i;
            s_axil_wstrb = 4'hf;
            // Alternate which channel offers first. This RAM accepts both together.
            s_axil_awvalid = i[0];
            s_axil_wvalid = !i[0];
            repeat (2) @(negedge clk);
            s_axil_awvalid = 1;
            s_axil_wvalid = 1;
            do @(posedge clk); while (!(s_axil_awready && s_axil_wready));
            @(negedge clk);
            s_axil_awvalid = 0;
            s_axil_wvalid = 0;
            wait (ram_bvalid);
            repeat (2) @(negedge clk);
            s_axil_bready = 1;
            @(posedge clk);
            if (!ram_bvalid || s_axil_bresp != 0) $fatal(1,"Write response");
            @(negedge clk);
            s_axil_araddr = s_axil_awaddr;
            s_axil_arvalid = 1;
            do @(posedge clk); while (!s_axil_arready);
            @(negedge clk);
            s_axil_arvalid = 0;
            wait (ram_rvalid);
            @(negedge clk);
            withdraw = i==7 && $test$plusargs("withdraw");
            @(negedge clk);
            withdraw = 0;
            corrupt = i==7 && $test$plusargs("corrupt");
            s_axil_rready = 1;
            @(posedge clk);
            if (!ram_rvalid || s_axil_rresp != 0 || ram_rdata !== s_axil_wdata)
                $fatal(1,"Readback failed at %0d", i);
            @(negedge clk);
            corrupt = 0;
            s_axil_rready = 0;
        end
        $finish;
    end
endmodule
