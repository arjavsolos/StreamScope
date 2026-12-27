`timescale 1ns/1ps
module bench;
    bit clk, rst = 1;
    always #5 clk = !clk;
    int unsigned sent, received;
    wire s_axis_tvalid = !rst && sent < 8;
    wire s_axis_tready, m_axis_tvalid, m_axis_tlast;
    wire [7:0] s_axis_tdata = 8'h41 + sent[7:0];
    wire s_axis_tlast = sent == 7;
    wire [15:0] m_axis_tdata;
    wire [1:0] m_axis_tkeep;
    wire m_axis_tready = 1;

    // No KEEP on the source interface. The unused DUT pin must be ignored.
    axis_adapter #(.S_DATA_WIDTH(8), .S_KEEP_ENABLE(0), .M_DATA_WIDTH(16)) dut (
        .clk, .rst, .s_axis_tvalid, .s_axis_tready, .s_axis_tdata, .s_axis_tlast,
        .s_axis_tkeep(1'b0), .s_axis_tid('0), .s_axis_tdest('0), .s_axis_tuser('0),
        .m_axis_tvalid, .m_axis_tready, .m_axis_tdata, .m_axis_tlast,
        .m_axis_tkeep, .m_axis_tid(), .m_axis_tdest(), .m_axis_tuser()
    );
    always @(posedge clk) if (!rst) begin
        if (s_axis_tvalid && s_axis_tready) sent <= sent + 1;
        if (m_axis_tvalid && m_axis_tready) begin
            if (m_axis_tdata !== 16'h4241 + received[15:0]*16'h0202 ||
                m_axis_tlast !== (received == 3)) $fatal(1, "Repacking failed");
            if (!$test$plusargs("before") && m_axis_tkeep !== 2'b11)
                $fatal(1, "Missing bytes");
            received <= received + 1;
        end
    end
    initial begin
        $dumpfile("trace.vcd");
        $dumpvars(0, bench);
        repeat (4) @(negedge clk);
        rst = 0;
        repeat (24) @(negedge clk);
        if (sent != 8 || received != 4) $fatal(1, "Incomplete drain");
        $finish;
    end
endmodule
