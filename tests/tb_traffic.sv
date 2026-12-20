module tb_traffic;
    bit clk, reset_n, start;
    bit [1:0] mode;
    wire tvalid,tready,tlast;
    wire [31:0] tdata;
    wire [3:0] tkeep;
    stream_traffic dut(.*);
    task automatic tick;
        #5 clk=1; #5 clk=0;
    endtask
    initial begin
        int word_no;
        tick(); reset_n=1;
        for (int m=0;m<4;m++) begin
            start=1; mode=m[1:0]; tick(); start=0; mode=0;
            word_no=0;
            for (int n=0;n<1100;n++) begin
                if (tvalid!=(n!=0 && !(n==259 && m==1)) ||
                    tready!=(n%8!=1 && n%8!=2) || tkeep!=15) $fatal;
                if (tvalid && (tdata!=(word_no ^ (n==259 && m==3 ? 1 : 0))
                    || tlast!=((word_no%16==15) ^ (n==259 && m==2)))) $fatal;
                if (tvalid && tready) word_no++;
                tick();
            end
        end
        $display("PASS FIFO traffic and single fault per run");
        $finish;
    end
endmodule
