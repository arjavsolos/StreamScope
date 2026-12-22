`timescale 1ns/1ps
module bench;
    bit clk, rst = 1;
    always #5 clk = !clk;
    int unsigned sent, received, cycle;
    wire s_axis_tvalid = !rst && sent < 512;
    wire s_axis_tready, m_axis_tvalid, m_axis_tlast, m_axis_tuser;
    wire m_axis_tready = cycle % 13 >= 5;
    wire [31:0] s_axis_tdata = sent, m_axis_tdata;
    wire s_axis_tlast = sent[2:0] == 7;
    wire [3:0] s_axis_tkeep = s_axis_tlast ? 4'h3 : 4'hf;
    wire [3:0] m_axis_tkeep;
    wire s_axis_tuser = sent[2:0] == 0;
    axis_register #(.DATA_WIDTH(32)) dut (
        .s_axis_tid(8'd0), .s_axis_tdest(8'd0), .m_axis_tid(), .m_axis_tdest(), .*
    );

    initial begin
        $dumpfile("register.vcd");
        $dumpvars(0, bench);
        repeat (4) @(negedge clk);
        rst = 0;
        repeat (1000) @(negedge clk);
        if (received != 512 || sent != 512) $fatal(1, "Incomplete transfer");
        $finish;
    end

    always @(posedge clk) if (!rst) begin
        cycle <= cycle + 1;
        if (s_axis_tvalid && s_axis_tready) sent <= sent + 1;
        if (m_axis_tvalid && m_axis_tready) begin
            if (m_axis_tdata !== received || m_axis_tlast !== (received % 8 == 7)
                || m_axis_tkeep !== (received % 8 == 7 ? 4'h3 : 4'hf)
                || m_axis_tuser !== (received % 8 == 0))
                $fatal(1, "Unexpected beat %d", received);
            received <= received + 1;
        end
    end
endmodule
