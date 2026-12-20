`timescale 1ns/1ps
// One independent packet source and throttled receiver per instance.
module lane #(parameter integer N=0, W=32)(input wire clk, rst, input int tick);
    int sent, received;
    wire s_tvalid = !rst && sent<512;
    wire s_tready, m_tvalid, m_tlast;
    wire s_tlast = sent%8==7;
    wire [3:0] s_tkeep = s_tlast ? 3 : 15;
    wire [7:0] base = 8'(sent*4);
    wire [31:0] s_tdata = {base+8'd3,base+8'd2,base+8'd1,base};
    wire m_tready = tick%17>=5 && tick%7!=0;
    wire [W-1:0] m_tdata;
    wire [W/8-1:0] m_tkeep;
    `define PORTS .clk(clk),.rst(rst),.s_axis_tdata(s_tdata),.s_axis_tvalid(s_tvalid),.s_axis_tready(s_tready),.s_axis_tlast(s_tlast),.s_axis_tkeep(s_tkeep),.s_axis_tid(8'd0),.s_axis_tdest(8'd0),.s_axis_tuser(1'b0),.m_axis_tvalid(m_tvalid),.m_axis_tready(m_tready),.m_axis_tdata(m_tdata),.m_axis_tkeep(m_tkeep),.m_axis_tlast(m_tlast)
    `define STD .DATA_WIDTH(32),.ID_ENABLE(1),.DEST_ENABLE(1)
    generate
        if (N==0) axis_register #(`STD) dut(`PORTS);
        if (N==1) axis_pipeline_register #(`STD) dut(`PORTS);
        if (N==2) axis_pipeline_fifo #(`STD) dut(`PORTS);
        if (N==3) axis_srl_register #(`STD) dut(`PORTS);
        if (N==4) axis_srl_fifo #(`STD) dut(`PORTS);
        if (N==5) axis_fifo #(`STD,.DEPTH(64)) dut(`PORTS,.pause_req(1'b0));
        if (N==6) axis_adapter #(.S_DATA_WIDTH(32),.M_DATA_WIDTH(W)) dut(`PORTS);
        if (N==7) axis_fifo_adapter #(.S_DATA_WIDTH(32),.M_DATA_WIDTH(W),.ID_ENABLE(1),.DEST_ENABLE(1),.DEPTH(64)) dut(`PORTS,.pause_req(1'b0));
        if (N==8) axis_frame_length_adjust #(`STD) dut(`PORTS,.status_ready(1'b1),.length_min(16'd8),.length_max(16'd64));
        if (N==9) axis_frame_length_adjust_fifo #(`STD,.FRAME_FIFO_DEPTH(128)) dut(`PORTS,.m_axis_hdr_ready(1'b1),.length_min(16'd8),.length_max(16'd64));
    endgenerate
    `undef STD
    `undef PORTS
    always @(posedge clk) if (!rst) begin
        if (s_tvalid && s_tready) sent<=sent+1;
        if (m_tvalid && m_tready) begin
            int n;
            n=received;
            for (int k=0;k<W/8;k++) if (m_tkeep[k]) begin
                if (m_tdata[8*k+:8]!=8'(32*(n/30)+n%30)) $fatal(1,"lane %d byte %d",N,n);
                n++;
            end
            if (n==received || n/30-received/30!=int'(m_tlast) || (m_tlast && n%30!=0))
                $fatal(1,"lane %d boundary %d",N,n);
            received<=n;
        end
    end
    final if (sent!=512 || received!=1920) $fatal(1,"lane %d incomplete",N);
endmodule

module suite;
    bit clk,rst;
    int tick;
    lane #(.N(0),.W(32)) axis_register(.*);
    lane #(.N(1),.W(32)) axis_pipeline_register(.*);
    lane #(.N(2),.W(32)) axis_pipeline_fifo(.*);
    lane #(.N(3),.W(32)) axis_srl_register(.*);
    lane #(.N(4),.W(32)) axis_srl_fifo(.*);
    lane #(.N(5),.W(32)) axis_fifo(.*);
    lane #(.N(6),.W(64)) axis_adapter(.*);
    lane #(.N(7),.W(16)) axis_fifo_adapter(.*);
    lane #(.N(8),.W(32)) axis_frame_length_adjust(.*);
    lane #(.N(9),.W(32)) axis_frame_length_adjust_fifo(.*);
    initial begin
        $dumpfile("suite.vcd"); $dumpvars(0,suite);
        for(tick=0;tick<1850;tick++) begin
            rst=tick<4;
            #5 clk=1; #5 clk=0;
        end
        $finish;
    end
endmodule
