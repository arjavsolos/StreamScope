`timescale 1ns/1ps
module banks;
    bit clk, rst = 1;
    always #5 clk = !clk;
    wire reset_n = !rst;
    bit [3:0] s_axi_awid, s_axi_arid;
    bit [15:0] s_axi_awaddr, s_axi_araddr;
    bit [7:0] s_axi_awlen, s_axi_arlen;
    bit [2:0] s_axi_awsize = 2, s_axi_arsize = 2;
    wire [1:0] s_axi_awburst = 1, s_axi_arburst = 1;
    wire s_axi_awlock = 0, s_axi_arlock = 0;
    wire [3:0] s_axi_awcache = 0, s_axi_arcache = 0;
    wire [2:0] s_axi_awprot = 0, s_axi_arprot = 0;
    bit s_axi_awvalid, s_axi_arvalid, s_axi_wvalid, s_axi_wlast;
    bit s_axi_bready, s_axi_rready;
    wire s_axi_awready, s_axi_arready, s_axi_wready;
    wire s_axi_bvalid, s_axi_rvalid, s_axi_rlast;
    wire [3:0] s_axi_bid, s_axi_rid;
    wire [1:0] s_axi_bresp, s_axi_rresp;
    bit [31:0] s_axi_wdata;
    wire [3:0] s_axi_wstrb = 15;
    wire [1:0] awready, wready, arready, bvalid, rvalid, rlast;
    wire [3:0] bid[2], rid[2];
    wire [1:0] bresp[2], rresp[2];
    wire [31:0] data[2];
    bit select_b, select_r, enable_b, enable_r, inject;

    // The driver holds AWADDR through WLAST. Separate response grants stay
    // locked until acceptance, including every cycle of backpressure.
    wire wb = s_axi_awaddr[6];
    wire rb = s_axi_araddr[6];
    assign s_axi_awready = awready[wb];
    assign s_axi_wready = wready[wb];
    assign s_axi_arready = arready[rb];
    assign s_axi_bvalid = enable_b && bvalid[select_b];
    assign s_axi_bid = bid[select_b];
    assign s_axi_bresp = bresp[select_b];
    assign s_axi_rvalid = enable_r && rvalid[select_r];
    assign s_axi_rid = rid[select_r];
    assign s_axi_rresp = rresp[select_r];
    assign s_axi_rlast = rlast[select_r];
    wire [31:0] s_axi_rdata = data[select_r] ^ (inject && s_axi_rlast ? 32'h100 : 0);

    for (genvar i=0; i<2; i++) begin : bank
        axi_ram #(.ADDR_WIDTH(16), .ID_WIDTH(4)) dut (
            .s_axi_awvalid(s_axi_awvalid && wb==i), .s_axi_awready(awready[i]),
            .s_axi_wvalid(s_axi_wvalid && wb==i), .s_axi_wready(wready[i]),
            .s_axi_arvalid(s_axi_arvalid && rb==i), .s_axi_arready(arready[i]),
            .s_axi_bvalid(bvalid[i]), .s_axi_bid(bid[i]), .s_axi_bresp(bresp[i]),
            .s_axi_bready(s_axi_bready && enable_b && select_b==i),
            .s_axi_rvalid(rvalid[i]), .s_axi_rid(rid[i]), .s_axi_rresp(rresp[i]),
            .s_axi_rdata(data[i]), .s_axi_rlast(rlast[i]),
            .s_axi_rready(s_axi_rready && enable_r && select_r==i), .*
        );
    end

    integer fd, cycle = 0;
    always @(posedge clk) begin
        cycle <= cycle + 1;
        if (s_axi_awvalid && s_axi_awready) $fdisplay(fd, "aw %0d %0d", cycle+1, s_axi_awid);
        if (s_axi_wvalid && s_axi_wready && s_axi_wlast) $fdisplay(fd, "w %0d %0d", cycle+1, s_axi_awid);
        if (s_axi_bvalid && s_axi_bready) $fdisplay(fd, "b %0d %0d", cycle+1, s_axi_bid);
        if (s_axi_arvalid && s_axi_arready) $fdisplay(fd, "ar %0d %0d", cycle+1, s_axi_arid);
        if (s_axi_rvalid && s_axi_rready) $fdisplay(fd, "r %0d %0d", cycle+1, s_axi_rid);
    end

    initial #100000 $fatal(1,"Banked RAM timeout");
    initial begin
        fd = $fopen("edges.txt", "w");
        if (!fd) $fatal(1,"Cannot open edge log");
        inject = $test$plusargs("fault");
        $dumpfile("bus.vcd");
        $dumpvars(0,banks);
        repeat (4) @(negedge clk);
        rst = 0;
        for (int n=0; n<32; n+=2) begin
            for (int i=n; i<n+2; i++) begin
                s_axi_awid = i[3:0];
                s_axi_awaddr = 64*i;
                s_axi_awlen = 3;
                s_axi_awvalid = 1;
                do @(posedge clk); while (!s_axi_awready);
                @(negedge clk);
                s_axi_awvalid = 0;
                for (int j=0; j<4; j++) begin
                    s_axi_wvalid = 1;
                    s_axi_wlast = j==3;
                    s_axi_wdata = 32'ha5000000 + 256*i + j;
                    do @(posedge clk); while (!s_axi_wready);
                    @(negedge clk);
                end
                s_axi_wvalid = 0;
            end
            enable_b = 1;
            for (int i=n+1; i>=n; i--) begin
                select_b = i[0];
                repeat (2) @(negedge clk);
                s_axi_bready = 1;
                do @(posedge clk); while (!s_axi_bvalid);
                if (s_axi_bid !== i[3:0] || s_axi_bresp !== 0) $fatal(1,"Bad B response");
                @(negedge clk);
                s_axi_bready = 0;
            end
            enable_b = 0;
            for (int i=n; i<n+2; i++) begin
                s_axi_arid = i[3:0];
                s_axi_araddr = 64*i;
                s_axi_arlen = 3;
                s_axi_arvalid = 1;
                do @(posedge clk); while (!s_axi_arready);
                @(negedge clk);
                s_axi_arvalid = 0;
            end
            enable_r = 1;
            for (int j=0; j<4; j++) begin
                for (int i=n+1; i>=n; i--) begin
                    select_r = i[0];
                    repeat (1+j%3) @(negedge clk);
                    s_axi_rready = 1;
                    do @(posedge clk); while (!s_axi_rvalid);
                    if (s_axi_rid !== i[3:0] || s_axi_rresp !== 0 ||
                        s_axi_rlast !== (j==3) || data[select_r] !== (32'ha5000000 + 256*i + j))
                        $fatal(1,"Bad RAM read at burst %0d beat %0d",i,j);
                    @(negedge clk);
                    s_axi_rready = 0;
                end
            end
            enable_r = 0;
        end
        $fclose(fd);
        $finish;
    end
endmodule
