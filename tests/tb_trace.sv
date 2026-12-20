module tb_trace;
    bit clk,reset_n,arm,manual;
    bit [1:0] mode;
    bit [7:0] index_in;
    wire tvalid,tready,tlast,frozen;
    wire [3:0] tkeep;
    wire [31:0] tdata,event_cycle;
    wire [38:0] result;
    wire [8:0] count;
    wire [2:0] cause;
    logic [38:0] history [0:299];
    stream_traffic src(.start(arm),.*);
    axis_trace dut(.*);
    task automatic tick;
        #5 clk=1; #5 clk=0;
    endtask
    initial begin
        tick(); reset_n=1;
        for (int m=0;m<4;m++) begin
            mode=m[1:0]; arm=1; tick(); arm=0;
            for (int n=0;n<300;n++) begin
                history[n]={tvalid,tready,tlast,tkeep,tdata};
                manual=m==0 && n==259;
                tick();
                if (frozen!=(n>=292)) $fatal;
            end
            if (event_cycle!=260 || count!=256 || cause!=(m==3?3'd4:m[2:0])) $fatal;
            for (int j=0;j<256;j++) begin
                index_in=j[7:0]; tick();
                if (result!=history[j+36]) $fatal(1,"bad sample %d",j);
            end
        end
        $display("PASS 1024 chronological samples with aligned trigger at index 223");
        $finish;
    end
endmodule
