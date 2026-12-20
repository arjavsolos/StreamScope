`timescale 1ns/1ps
module pause_case;
    bit clk, rst;
    int tick, sent, received;
    wire s_tready, m_tvalid, m_tlast, pause_ack;
    wire s_tvalid = !rst && sent<8;
    wire [31:0] s_tdata = sent+1;
    wire s_tlast = sent%4==3;
    wire [3:0] s_tkeep=4'hf;
    wire [31:0] m_tdata;
    wire [3:0] m_tkeep;
    wire m_tready=tick>=15;
    wire pause_req=tick>=10 && tick<22;
    axis_fifo #(.DATA_WIDTH(32),.DEPTH(64),.ID_ENABLE(1),.DEST_ENABLE(1),
                .PAUSE_ENABLE(1),.FRAME_PAUSE(1)) dut(
        .clk(clk),.rst(rst),.pause_req(pause_req),.pause_ack(pause_ack),
        .s_axis_tvalid(s_tvalid),.s_axis_tready(s_tready),.s_axis_tdata(s_tdata),
        .s_axis_tkeep(s_tkeep),.s_axis_tlast(s_tlast),.s_axis_tid(8'd0),
        .s_axis_tdest(8'd0),.s_axis_tuser(1'b0),.m_axis_tvalid(m_tvalid),
        .m_axis_tready(m_tready),.m_axis_tdata(m_tdata),.m_axis_tkeep(m_tkeep),
        .m_axis_tlast(m_tlast));
    always @(posedge clk) if (!rst) begin
        if (s_tvalid && s_tready) sent<=sent+1;
        if (tick==10 && !m_tvalid) $fatal(1,"Missing stalled offer");
        if (m_tvalid && m_tready) begin
            if (m_tdata!=received+1 || m_tkeep!=15 || m_tlast!=(received%4==3))
                $fatal(1,"Unexpected accepted word");
            received<=received+1;
        end
    end
    initial begin
        $dumpfile("pause.vcd"); $dumpvars(0,pause_case);
        for (tick=0;tick<40;tick++) begin
            rst=tick<2;
            #5 clk=1; #5 clk=0;
        end
        if (sent!=8 || received!=8) $fatal(1,"Transfer count mismatch");
        $finish;
    end
endmodule
