`timescale 1ns/1ps
module bench;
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
    wire [31:0] ram_data;
    bit [31:0] fault;
    bit scripted;
    int base, count, wid, rid, bdelay;
    int data[64], mask[64], expected[64], flip[64], wgap[64], rgap[64];
    wire [31:0] s_axi_rdata = ram_data ^ fault;
    bit [3:0] s_axi_wstrb = 15;

    axi_ram #(.ADDR_WIDTH(16), .ID_WIDTH(4)) dut (.s_axi_rdata(ram_data), .*);

    function automatic int length(input int n);
        if (scripted) return count;
        return 1 << (n%9);
    endfunction

    function automatic bit [15:0] location(input int n);
        if (scripted) return base;
        if (n==17) return $test$plusargs("cross") ? 16'h8ffc : 16'h8c00;
        return 16'(n*1024);
    endfunction

    task automatic write_burst(input int n);
        s_axi_awaddr = location(n);
        s_axi_awid = scripted ? wid : 4'(n);
        s_axi_awlen = 8'(length(n)-1);
        s_axi_awvalid = 1;
        do @(posedge clk); while (!s_axi_awready);
        @(negedge clk);
        s_axi_awvalid = 0;
        for (int j=0; j<length(n); j++) begin
            if (scripted) begin
                s_axi_wvalid = 0;
                repeat (wgap[j]) @(negedge clk);
                s_axi_wstrb = mask[j];
            end
            s_axi_wdata = scripted ? data[j] : 32'hb0000000 + n*256 + j;
            s_axi_wvalid = 1;
            s_axi_wlast = j == length(n)-1;
            do @(posedge clk); while (!s_axi_wready);
            @(negedge clk);
        end
        s_axi_wvalid = 0;
        repeat (scripted ? bdelay : 3) @(negedge clk);
        s_axi_bready = 1;
        do @(posedge clk); while (!s_axi_bvalid);
        if (s_axi_bid !== s_axi_awid || s_axi_bresp !== 0) $fatal(1,"Write response");
        @(negedge clk);
        s_axi_bready = 0;
    endtask

    task automatic read_burst(input int n);
        s_axi_araddr = location(n);
        s_axi_arid = scripted ? rid : 4'(n+5);
        s_axi_arlen = 8'(length(n)-1);
        s_axi_arvalid = 1;
        do @(posedge clk); while (!s_axi_arready);
        @(negedge clk);
        s_axi_arvalid = 0;
        for (int j=0; j<length(n); j++) begin
            if (scripted) begin
                fault = flip[j];
                repeat (rgap[j]) @(negedge clk);
            end else if ($test$plusargs("corrupt") && n==8 && j==42)
                fault = 32'h00010000;
            if (!scripted && j%7==0) repeat (2) @(negedge clk);
            s_axi_rready = 1;
            do @(posedge clk); while (!s_axi_rvalid);
            if (s_axi_rid !== s_axi_arid || s_axi_rresp !== 0 ||
                s_axi_rlast !== (j==length(n)-1) ||
                ram_data !== (scripted ? expected[j] : 32'hb0000000+n*256+j))
                $fatal(1,"Readback burst %0d beat %0d",n,j);
            @(negedge clk);
            s_axi_rready = 0;
            fault = 0;
        end
    endtask

    integer log_fd, sample = 0;
    // Log accepted transfers directly, independently of waveform decoding.
    always @(posedge clk) begin
        sample <= sample + 1;
        if (scripted) begin
            if (s_axi_awvalid && s_axi_awready) $fdisplay(log_fd, "aw %0d", sample + 1);
            if (s_axi_wvalid && s_axi_wready && s_axi_wlast) $fdisplay(log_fd, "w %0d", sample + 1);
            if (s_axi_bvalid && s_axi_bready) $fdisplay(log_fd, "b %0d", sample + 1);
            if (s_axi_arvalid && s_axi_arready) $fdisplay(log_fd, "ar %0d", sample + 1);
            if (s_axi_rvalid && s_axi_rready) $fdisplay(log_fd, "r %0d", sample + 1);
        end
    end

    task automatic run_vectors;
        int fd, groups, size;
        log_fd = $fopen("edges.txt", "w");
        if (!log_fd) $fatal(1, "Cannot open edge log");
        fd = $fopen("vectors.txt", "r");
        if (!fd || $fscanf(fd, "%d", groups) != 1 || groups < 1)
            $fatal(1, "Missing vector count");
        for (int n=0; n<groups; n++) begin
            if ($fscanf(fd, "%d %d %d %d %d %d", base, count, wid, rid, bdelay, size) != 6 ||
                size < 0 || size > 2 ||
                count < 1 || count > 64)
                $fatal(1, "Invalid burst %0d", n);
            s_axi_awsize = size[2:0];
            s_axi_arsize = size[2:0];
            for (int j=0; j<count; j++)
                if ($fscanf(fd, "%h %h %h %h %d %d", data[j], mask[j], expected[j],
                            flip[j], wgap[j], rgap[j]) != 6)
                    $fatal(1, "Invalid burst %0d beat %0d", n, j);
            write_burst(n);
            read_burst(n);
        end
        $fclose(fd);
        $fclose(log_fd);
    endtask

    initial #200000 $fatal(1,"Timeout");
    initial begin
        $dumpfile("bus.vcd");
        $dumpvars(0,bench);
        repeat (4) @(negedge clk);
        rst = 0;
        scripted = $test$plusargs("vectors");
        if (scripted) run_vectors();
        else begin
            write_burst(0);
            for (int n=1; n<18; n++) begin
                fork
                    begin write_burst(n); end
                    begin read_burst(n-1); end
                join
            end
            read_burst(17);
        end
        $finish;
    end
endmodule
