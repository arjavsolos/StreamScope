module bench;
    bit s_pclk, m_pclk, s_presetn, s_psel, s_penable, s_pwrite;
    bit [11:0] s_paddr;
    bit [31:0] s_pwdata;
    wire s_pready, s_pslverr, m_presetn, m_psel, m_penable, m_pready, m_pwrite, m_pslverr;
    wire [11:0] m_paddr;
    wire [31:0] s_prdata, m_prdata, m_pwdata;
    wire [3:0] m_pwstrb;
    wire [2:0] m_pprot;
    always #5 s_pclk = !s_pclk;
    initial begin
        if ($test$plusargs("fast")) forever #2 m_pclk = !m_pclk;
        else forever #8 m_pclk = !m_pclk;
    end

    apbxclk bridge (
        .S_APB_PCLK(s_pclk), .S_PRESETn(s_presetn), .S_APB_PSEL(s_psel),
        .S_APB_PENABLE(s_penable), .S_APB_PREADY(s_pready), .S_APB_PADDR(s_paddr),
        .S_APB_PWRITE(s_pwrite), .S_APB_PWDATA(s_pwdata), .S_APB_PWSTRB({4{s_pwrite}}),
        .S_APB_PPROT(3'b0), .S_APB_PRDATA(s_prdata), .S_APB_PSLVERR(s_pslverr),
        .M_APB_PCLK(m_pclk), .M_PRESETn(m_presetn), .M_APB_PSEL(m_psel),
        .M_APB_PENABLE(m_penable), .M_APB_PREADY(m_pready), .M_APB_PADDR(m_paddr),
        .M_APB_PWRITE(m_pwrite), .M_APB_PWDATA(m_pwdata), .M_APB_PWSTRB(m_pwstrb),
        .M_APB_PPROT(m_pprot), .M_APB_PRDATA(m_prdata), .M_APB_PSLVERR(m_pslverr)
    );

    apbslave memory (
        .PCLK(m_pclk), .PRESETn(m_presetn), .PSEL(m_psel), .PENABLE(m_penable),
        .PREADY(m_pready), .PADDR(m_paddr), .PWRITE(m_pwrite), .PWDATA(m_pwdata),
        .PWSTRB(m_pwstrb), .PPROT(m_pprot), .PRDATA(m_prdata), .PSLVERR(m_pslverr)
    );

    integer fd, src_cycle = 0, dst_cycle = 0;
    always @(posedge s_pclk) begin
        src_cycle <= src_cycle + 1;
        if (s_presetn && s_psel && s_penable)
            $fdisplay(fd, "s %0d %0d", src_cycle+1, s_pready);
    end
    always @(posedge m_pclk) begin
        dst_cycle <= dst_cycle + 1;
        if (m_presetn && m_psel && m_penable)
            $fdisplay(fd, "m %0d %0d", dst_cycle+1, m_pready);
    end

    initial #100000 $fatal(1,"APB bridge timeout");
    initial begin
        fd = $fopen("access.txt","w");
        if (fd == 0) $fatal(1,"Cannot open access log");
        $dumpfile("bus.vcd");
        $dumpvars(0,bench);
        repeat (5) @(negedge s_pclk);
        s_presetn = 1;
        repeat (8) @(negedge s_pclk);
        for (int n=0; n<128; n++) begin
            // Fill 64 words and read them back in reverse order.
            s_psel = 1;
            s_pwrite = n < 64;
            s_paddr = 12'(4 * (s_pwrite ? n : 127-n));
            s_pwdata = s_pwrite ? 32'hcafe0000 + n : 0;
            @(negedge s_pclk);
            s_penable = 1;
            do @(posedge s_pclk); while (!s_pready);
            if (s_pslverr || (!s_pwrite && s_prdata !== (32'hcafe0000 + (127-n))))
                $fatal(1,"APB transfer %0d failed",n);
            @(negedge s_pclk);
            s_penable = 0;
            s_psel = 0;
            if (n%4 == 3) repeat (3) @(negedge s_pclk);
        end
        repeat (8) @(negedge s_pclk);
        $fclose(fd);
        $finish;
    end
endmodule
