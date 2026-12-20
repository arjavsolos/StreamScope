module tb_capture #(parameter integer DEMO=1);
    bit clk,reset_n,aw,w,b,ar,r;
    bit [11:0] address;
    bit [31:0] data;
    bit [3:0] strb;
    wire awr,wr,arready,bv,rv,frozen;
    wire [1:0] br,rr;
    wire [31:0] value;
    bit valid,ready,last;
    bit [3:0] keep;
    bit [31:0] word_in;
    streamscope_trace #(.DEMO(DEMO)) dut(
        .clk(clk),.reset_n(reset_n),.frozen(frozen),
        .probe_valid(valid),.probe_ready(ready),.probe_last(last),.probe_keep(keep),.probe_data(word_in),
        .s_axi_awaddr(address),.s_axi_araddr(address),.s_axi_arprot(3'b0),.s_axi_awprot(3'b0),
        .s_axi_awvalid(aw),.s_axi_wvalid(w),.s_axi_bready(b),.s_axi_arvalid(ar),.s_axi_rready(r),
        .s_axi_wdata(data),.s_axi_wstrb(strb),.s_axi_awready(awr),.s_axi_wready(wr),
        .s_axi_arready(arready),.s_axi_bvalid(bv),.s_axi_rvalid(rv),.s_axi_bresp(br),
        .s_axi_rresp(rr),.s_axi_rdata(value));
    task automatic tick;
        #5 clk=1; #5 clk=0;
    endtask
    task automatic read_reg(input int offset, input bit error, output int v);
        address=offset[11:0]; ar=1;
        if (!arready) $fatal;
        tick(); ar=0; address=0; tick();
        v=value;
        repeat (3) begin
            if (!rv || rr!=(error?2:0) || value!=v || arready) $fatal;
            tick();
        end
        r=1; tick(); r=0;
    endtask
    task automatic write_reg(input bit data_first);
        aw=!data_first; w=data_first; tick();
        if (awr==aw || wr==w) $fatal;
        aw=data_first; w=!data_first; tick();
        aw=0; w=0; tick(); tick();
        if (!bv || br!=(address==0?0:2) || awr || wr) $fatal;
        b=1; tick(); b=0;
    endtask
    initial begin
        int v,flags,fd;
        tick(); reset_n=1; tick();
        read_reg(0,0,v); if (v!=32'h53535431) $fatal;
        read_reg(2048,1,v);
        strb=15; address=4; data=13; write_reg(0);
        address=0; strb=0; write_reg(1); repeat(310) tick();
        if (frozen) $fatal;
        strb=1; write_reg(1);
        if (DEMO==0) begin
            // Upper bytes change while disabled. On acceptance the low
            // byte and LAST both change, so the event mask must be 6.
            valid=1; keep=1; word_in=32'h12345640; tick();
            word_in=32'hffffff40; tick();
            ready=1; last=1; word_in=32'hffffff41; tick();
            valid=0; repeat(33) tick();
            if (!frozen) $fatal;
            read_reg(4,0,v); if ((v&255)!=13) $fatal;
            read_reg(8,0,flags);
            if ((v>>8)!=flags+32) $fatal;
            read_reg(2048+(flags-2)*8,0,v); if (v!=32'hffffff40) $fatal;
            read_reg(2048+(flags-1)*8,0,v); if (v!=32'hffffff41) $fatal;
            read_reg(2052+(flags-1)*8,0,v); if (v!=113) $fatal;
            read_reg(2048+(flags+32)*8,1,v);
            $display("PASS passive probe, byte enables, combined faults and short window");
            $finish;
        end
        repeat(300) tick();
        if (!frozen) $fatal;
        read_reg(4,0,v); if (v!=32'h10019) $fatal;
        read_reg(8,0,v); if (v!=260) $fatal;
        read_reg(12,0,v); if (v!=32) $fatal;
        fd=$fopen("build/trace.json","w");
        if (fd==0) $fatal;
        $fwrite(fd,"{\"simulated\":true,\"cycle\":260,\"cause\":4,\"post\":32,\"samples\":[");
        for (int j=0;j<256;j++) begin
            read_reg(2048+j*8,0,v);
            read_reg(2052+j*8,0,flags);
            if (j>0) $fwrite(fd,",");
            $fwrite(fd,"[%0d,%0d]",v,flags);
        end
        $fdisplay(fd,"]}");
        $fclose(fd);
        address=0; data=1; write_reg(0); repeat(320) tick();
        if (frozen) $fatal;
        data=2; write_reg(1); repeat(40) tick();
        read_reg(4,0,v); if (v!=32'h10011) $fatal;
        $display("PASS AXI trace readout, delayed channels, backpressure and manual trigger");
        $finish;
    end
endmodule
