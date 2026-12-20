module tb_ring;
    bit clk,reset_n,arm,sample_en,trigger;
    bit [38:0] sample;
    bit [2:0] index_in;
    wire [38:0] result, immediate;
    wire frozen, stopped;
    wire [3:0] count, size;
    trace_ring #(.AW(3),.POST(2)) dut(.*);
    trace_ring #(.AW(3),.POST(0)) zero_post(.result(immediate),.frozen(stopped),.count(size),.*);
    task automatic tick;
        #5 clk=1; #5 clk=0;
    endtask
    initial begin
        tick(); reset_n=1;
        for (int n=1;n<=34;n++) begin
            arm=1; tick(); arm=0;
            if (count!=0 || frozen || result!=0 || stopped) $fatal;
            for (int j=1;j<=n+5;j++) begin
                sample_en=0; trigger=1; tick();
                sample_en=1; trigger=j>=n; sample=39'(j); tick();
                if (frozen!=(j>=n+2) || stopped!=(j>=n)) $fatal;
            end
            if (int'(count)!=((n+2>8)?8:n+2) || int'(size)!=(n>8?8:n)) $fatal;
            for (int j=0;j<8;j++) begin
                index_in=j[2:0]; tick();
                if (int'(result)!=(j<int'(count)?n+3-int'(count)+j:0)) $fatal;
                if (int'(immediate)!=(j<int'(size)?n+1-int'(size)+j:0)) $fatal;
            end
        end
        reset_n=0; tick();
        if (frozen || count!=0 || result!=0) $fatal;
        $display("PASS ring wrap, gaps, zero post, early triggers and rearm");
        $finish;
    end
endmodule
