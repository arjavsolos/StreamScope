`timescale 1ns/1ps
module bench;
    bit clk, rst = 1;
    always #5 clk = !clk;
    int unsigned sent, received;
    wire s_axis_tvalid, s_axis_tready, m_axis_tvalid;
    bit enable, m_axis_tready, pause_req;
    wire [7:0] s_axis_tdata = 8'h41 + sent[7:0];
    wire [7:0] m_axis_tdata;
    assign s_axis_tvalid = enable && sent < 8;

    always @(posedge clk) if (!rst) begin
        if (s_axis_tvalid && s_axis_tready) sent <= sent + 1;
        if (m_axis_tvalid && m_axis_tready) begin
            if (!$test$plusargs("before") &&
                (received >= sent || m_axis_tdata !== 8'h41 + received[7:0]))
                $fatal(1, "Bad output at beat %d", received + 1);
            received <= received + 1;
        end
    end

`ifdef PULP
    cc_passthrough_stream_fifo #(.Depth(4), .data_t(logic [7:0])) dut (
        .clk_i(clk), .rst_ni(!rst), .clr_i(1'b0), .flush_i(1'b0),
        .valid_i(s_axis_tvalid), .ready_o(s_axis_tready), .data_i(s_axis_tdata),
        .valid_o(m_axis_tvalid), .ready_i(m_axis_tready), .data_o(m_axis_tdata)
    );
`else
    axis_fifo #(.ID_ENABLE(1), .DEST_ENABLE(1), .DEPTH(16), .DATA_WIDTH(8), .PAUSE_ENABLE(1), .FRAME_PAUSE(1)) dut (
        .clk, .rst, .pause_req, .pause_ack(),
        .s_axis_tvalid, .s_axis_tready, .s_axis_tdata, .s_axis_tlast(1'b1),
        .s_axis_tkeep(1'b1), .s_axis_tid('0), .s_axis_tdest('0), .s_axis_tuser('0),
        .m_axis_tvalid, .m_axis_tready, .m_axis_tdata, .m_axis_tlast(),
        .m_axis_tkeep(), .m_axis_tid(), .m_axis_tdest(), .m_axis_tuser(),
        .status_depth(), .status_depth_commit(), .status_overflow(),
        .status_bad_frame(), .status_good_frame()
    );
`endif

    initial begin
        $dumpfile("trace.vcd");
        $dumpvars(0, bench);
        repeat (4) @(negedge clk);
        rst = 0;
`ifdef PULP
        if ($test$plusargs("empty")) begin
            m_axis_tready = 1;
            repeat (2) @(negedge clk);
            enable = 1;
        end else begin
            enable = 1;
            repeat (5) @(negedge clk); // hold the fifth offer while full
        end
`else
        enable = 1;
        while (!m_axis_tvalid) @(negedge clk);
        pause_req = 1;
        repeat (2) @(negedge clk);
        pause_req = 0;
        repeat (2) @(negedge clk);
`endif
        m_axis_tready = 1;
        repeat (24) @(negedge clk);
        if (!$test$plusargs("before") && (received != 8 || sent != 8))
            $fatal(1, "Incomplete drain");
        $finish;
    end
    initial #1000 $fatal(1, "Timeout");
endmodule
