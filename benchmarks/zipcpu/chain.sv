module chain;
    bit clk, rst = 1;
    always #5 clk = !clk;
    int unsigned sent, received, cycle;
    wire offer = sent < 512 && !rst;
    wire accept, available, valid;
    wire [31:0] middle, result;
    wire ready;
    wire take = cycle % 13 >= 5;
    skidbuffer #(.DW(32), .OPT_OUTREG(0)) first
        (clk, rst, offer, accept, sent, available, ready, middle);
    skidbuffer #(.DW(32), .OPT_OUTREG(1)) second
        (clk, rst, available, ready, middle, valid, take, result);

    initial begin
        $dumpfile("chain.vcd");
        $dumpvars(0, chain);
        repeat (4) @(negedge clk);
        rst = 0;
        repeat (1000) @(negedge clk);
        if (received != 512 || sent != 512) $fatal(1, "Incomplete transfer");
        $finish;
    end
    always @(posedge clk) if (!rst) begin
        cycle <= cycle + 1;
        if (offer && accept) sent <= sent + 1;
        if (valid && take) begin
            if (result !== received) $fatal(1, "Unexpected output");
            received <= received + 1;
        end
    end
endmodule
