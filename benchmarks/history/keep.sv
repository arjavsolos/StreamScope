`timescale 1ns/1ps
// S_KEEP_ENABLE=0 makes every input byte valid regardless of the tied pin.
module probe #(parameter integer W=8)(input wire clk,rst, input int tick);
    int sent;
    wire s_tvalid=!rst && sent<32;
    wire [7:0] s_tdata=8'(sent+1);
    wire s_tlast=sent%8==7;
    wire s_tready,m_tvalid,m_tlast;
    wire m_tready=tick%5!=0;
    wire [W-1:0] m_tdata;
    wire [W/8-1:0] m_tkeep;
    axis_adapter #(.S_DATA_WIDTH(8),.S_KEEP_ENABLE(0),
                   .M_DATA_WIDTH(W),.M_KEEP_ENABLE(1)) dut(
        .clk(clk),.rst(rst),.s_axis_tdata(s_tdata),.s_axis_tkeep(1'b0),
        .s_axis_tvalid(s_tvalid),.s_axis_tready(s_tready),.s_axis_tlast(s_tlast),
        .s_axis_tid(8'b0),.s_axis_tdest(8'b0),.s_axis_tuser(1'b0),
        .m_axis_tdata(m_tdata),.m_axis_tkeep(m_tkeep),.m_axis_tlast(m_tlast),
        .m_axis_tvalid(m_tvalid),.m_axis_tready(m_tready),
        .m_axis_tid(),.m_axis_tdest(),.m_axis_tuser());
    always @(posedge clk) if (s_tvalid && s_tready) sent<=sent+1;
    final if (sent!=32) $fatal(1,"Incomplete stimulus");
endmodule

module history;
    bit clk,rst;
    int tick;
    probe bypass(.*);
    probe #(.W(32)) packed_out(.*);
    initial begin
        $dumpfile("run.vcd"); $dumpvars(0,history);
        for (tick=0;tick<80;tick++) begin
            rst=tick<3;
            #5 clk=1; #5 clk=0;
        end
        $finish;
    end
endmodule
