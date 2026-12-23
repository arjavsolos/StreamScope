module wait_bench;
    bit pclk, presetn, psel, penable, pwrite, inject_error;
    bit [31:0] pwdata, word;
    wire [11:0] paddr = 12'h00c;
    integer delay_cycles, remaining;
    always #5 pclk = !pclk;

    // Present exactly one setup cycle to GPIO before each successful access.
    // Rejected requests never reach the register.
    wire gpio_select = psel && !inject_error &&
                       (penable ? remaining <= 1 : delay_cycles == 0);
    wire gpio_enable = gpio_select && penable && remaining == 0;
    wire gpio_ready, gpio_error;
    wire [31:0] gpio_read;
    wire pready = psel && penable && remaining == 0 && (inject_error || gpio_ready);
    wire pslverr = pready && (inject_error || gpio_error);
    wire [31:0] prdata = inject_error ? 32'hdeadbeef : gpio_read;

    always @(posedge pclk) begin
        if (!presetn) remaining <= 0;
        else if (psel && !penable) remaining <= delay_cycles;
        else if (psel && penable && remaining > 0) remaining <= remaining - 1;
    end

    apb_gpio dut (
        .HCLK(pclk), .HRESETn(presetn), .dft_cg_enable_i(1'b0),
        .PADDR(paddr), .PSEL(gpio_select), .PENABLE(gpio_enable), .PWRITE(pwrite),
        .PWDATA(pwdata), .PRDATA(gpio_read), .PREADY(gpio_ready), .PSLVERR(gpio_error),
        .gpio_in(32'b0), .gpio_in_sync(), .gpio_dir(), .gpio_out(),
        .gpio_padcfg(), .interrupt()
    );

    initial begin
        $dumpfile("waits.vcd");
        $dumpvars(0, wait_bench);
        repeat (3) @(negedge pclk);
        presetn = 1;
        psel = 1;
        for (int i=0; i<64; i++) begin
            word = 32'ha50f0000 ^ i;
            for (int op=0; op<4; op++) begin
                delay_cycles = (3*i + 5*op) % 16;
                pwrite = op < 2;
                inject_error = op == 1 || op == 2;
                pwdata = op == 1 ? ~word : word;
                penable = 0;
                @(negedge pclk);
                penable = 1;
                repeat (delay_cycles) begin
                    @(posedge pclk);
                    if (pready !== 0) $fatal(1, "Early response at %0t", $time);
                end
                @(posedge pclk);
                if (pready !== 1 || pslverr !== inject_error || (op == 3 && prdata !== word))
                    $fatal(1, "Unexpected GPIO response at %0t", $time);
                @(negedge pclk);
            end
        end
        psel = 0;
        penable = 0;
        @(negedge pclk);
        $finish;
    end
endmodule
