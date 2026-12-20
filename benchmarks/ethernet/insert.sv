`timescale 1ns/1ps
module ethernet;
    bit clk, rst;
    int tick, length, offset, output_file;
    wire [7:0] s_axis_tdata=8'(length+offset*13);
    wire s_axis_tvalid=!rst && length<=80;
    wire s_axis_tready;
    wire s_axis_tlast=offset==length-1;
    wire s_axis_tuser=0;
    wire [7:0] m_axis_tdata;
    wire m_axis_tvalid, m_axis_tlast, m_axis_tuser, busy;
    wire m_axis_tready=tick%19>=6 && tick%7!=0;

    axis_eth_fcs_insert #(.ENABLE_PADDING(1)) dut(.*);
    always @(posedge clk) if (!rst) begin
        if (s_axis_tvalid && s_axis_tready) begin
            if (s_axis_tlast) begin
                offset<=0;
                length<=length+1;
            end else offset<=offset+1;
        end
        if (m_axis_tvalid && m_axis_tready) begin
            if (m_axis_tuser) $fatal(1,"Unexpected bad frame");
            $fwrite(output_file,"%02x",m_axis_tdata);
            if (m_axis_tlast) $fwrite(output_file,"\n");
        end
    end
    initial begin
        length=14;
        output_file=$fopen("frames.hex","w");
        if (!output_file) $fatal;
        $dumpfile("ethernet.vcd"); $dumpvars(0,ethernet);
        for (tick=0;tick<9000;tick++) begin
            rst=tick<3;
            #5 clk=1; #5 clk=0;
        end
        $fclose(output_file);
        if (length!=81 || busy || m_axis_tvalid) $fatal(1,"Incomplete run");
        $finish;
    end
endmodule
