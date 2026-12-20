`timescale 1ns/1ps
// Simulate unchanged upstream RTL. Only the final observation can be corrupted.
module bench;
    bit clk, rst, inject;
    int sent, received, tick;
    wire in_tvalid = !rst && sent < 1024;
    wire [31:0] in_tdata = sent;
    wire in_tlast = sent%8==7;
    wire [3:0] in_tkeep = in_tlast ? 4'h3 : 4'hf;
    wire in_tready, mid_tvalid, mid_tready, mid_tlast, out_tvalid, out_tlast;
    wire [31:0] mid_tdata, raw;
    wire [3:0] mid_tkeep, out_tkeep;
    wire out_tready = tick%37 >= 12 && tick%5 != 0;
    wire [31:0] out_tdata = raw ^ (inject && received==511 ? 32'd1 : 0);
    axis_pipeline_register #(.DATA_WIDTH(32),.LENGTH(3)) pipe (
        .clk(clk),.rst(rst),.s_axis_tvalid(in_tvalid),.s_axis_tready(in_tready),
        .s_axis_tdata(in_tdata),.s_axis_tkeep(in_tkeep),.s_axis_tlast(in_tlast),
        .s_axis_tid(8'b0),.s_axis_tdest(8'b0),.s_axis_tuser(1'b0),
        .m_axis_tvalid(mid_tvalid),.m_axis_tready(mid_tready),
        .m_axis_tdata(mid_tdata),.m_axis_tkeep(mid_tkeep),.m_axis_tlast(mid_tlast));
    axis_fifo #(.DATA_WIDTH(32),.DEPTH(64),.ID_ENABLE(1),.DEST_ENABLE(1)) fifo (
        .clk(clk),.rst(rst),.pause_req(1'b0),
        .s_axis_tvalid(mid_tvalid),.s_axis_tready(mid_tready),
        .s_axis_tdata(mid_tdata),.s_axis_tkeep(mid_tkeep),.s_axis_tlast(mid_tlast),
        .s_axis_tid(8'b0),.s_axis_tdest(8'b0),.s_axis_tuser(1'b0),
        .m_axis_tvalid(out_tvalid),.m_axis_tready(out_tready),
        .m_axis_tdata(raw),.m_axis_tkeep(out_tkeep),.m_axis_tlast(out_tlast));
    always @(posedge clk) if (!rst) begin
        if (in_tvalid && in_tready) sent <= sent+1;
        if (out_tvalid && out_tready) begin
            if (raw != received || out_tlast != (received%8==7) ||
                out_tkeep != (received%8==7 ? 3 : 15)) $fatal(1,"Upstream scoreboard failed");
            received <= received+1;
        end
    end
    initial begin
        inject=$test$plusargs("inject");
        $dumpfile("run.vcd"); $dumpvars(0,bench);
        for (tick=0;tick<2100;tick++) begin
            rst=tick<4;
            #5 clk=1; #5 clk=0;
        end
        if (sent!=1024 || received!=1024) $fatal(1,"Incomplete run");
        $finish;
    end
endmodule
