module bench;
    bit pclk, presetn, psel, penable, pwrite;
    bit [31:0] pwdata;
    wire [11:0] paddr = 12'h00c;
    wire [31:0] prdata;
    wire pready, pslverr;
    always #5 pclk = !pclk;

    apb_gpio dut (
        .HCLK(pclk), .HRESETn(presetn), .dft_cg_enable_i(1'b0),
        .PADDR(paddr), .PSEL(psel), .PENABLE(penable), .PWRITE(pwrite),
        .PWDATA(pwdata), .PRDATA(prdata), .PREADY(pready), .PSLVERR(pslverr),
        .gpio_in(32'b0), .gpio_in_sync(), .gpio_dir(), .gpio_out(),
        .gpio_padcfg(), .interrupt()
    );

    initial begin
        $dumpfile("bus.vcd");
        $dumpvars(0, bench);
        repeat (3) @(negedge pclk);
        presetn = 1;
        psel = 1;
        for (int i=0; i<32; i++) begin
            pwdata = 32'ha50f0000 ^ (1 << i);
            pwrite = 1;
            repeat (2) begin
                @(negedge pclk);
                penable = 1;
                @(posedge pclk);
                if (!pready || pslverr || (!pwrite && prdata !== pwdata))
                    $fatal(1, "GPIO transaction failed");
                @(negedge pclk);
                penable = 0;
                pwrite = 0;
            end
        end
        psel = 0;
        @(negedge pclk);
        $finish;
    end
endmodule
