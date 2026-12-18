module tb_pair;
    bit clk, reset_n, clear, in_valid, in_ready, in_last, out_valid, out_ready, out_last;
    bit [31:0] in_data, out_data;
    bit [3:0] in_keep, out_keep;
    wire [1:0] pending;
    wire [3:0] error;
    wire [31:0] matched;
    axis_pair #(.DEPTH(3)) dut(.*);
    wire [3:0] one_error;
    wire [31:0] one_matched;
    wire one_pending;
    axis_pair #(.DEPTH(1)) one(.pending(one_pending),.error(one_error),.matched(one_matched),.*);
    task automatic tick;
        #5 clk=1; #5 clk=0;
    endtask
    task automatic restart;
        clear=1; tick(); clear=0;
        in_last=0; out_last=0; in_keep=15; out_keep=15;
        in_ready=1; out_ready=1; in_valid=0; out_valid=0;
        if (error!=0 || pending!=0 || matched!=0 || one_error!=0 || one_pending || one_matched!=0) $fatal;
    endtask
    task automatic check_state(input [1:0] count,input [31:0] ok,input [3:0] code);
        if (pending!=count || matched!=ok || error!=code)
            $fatal(1,"pending %d matched %d error %d",pending,matched,error);
    endtask
    initial begin
        tick(); reset_n=1; restart();
        in_valid=1; out_valid=1; in_data=7; out_data=7; tick();
        check_state(0,1,0);
        in_keep=1; out_keep=1; out_data='hab07; tick();
        check_state(0,2,0);
        out_last=1; tick(); check_state(0,2,2);
        restart();
        in_valid=1; in_data=1; tick();
        in_data=2; out_valid=1; out_data=1; tick();
        if (one_error!=0 || !one_pending || one_matched!=1) $fatal;
        in_valid=0; out_data=2; tick();
        if (one_error!=0 || one_pending || one_matched!=2) $fatal;
        check_state(0,2,0);
        restart();
        in_valid=1;
        for (int i=0;i<3;i++) begin in_data=i; tick(); end
        check_state(3,0,0);
        out_valid=1;
        for (int i=0;i<2000;i++) begin
            out_data=i; in_data=i+3; tick(); check_state(3,i+1,0);
        end
        in_valid=0; out_ready=0; out_data=2000; repeat(8) tick();
        check_state(3,2000,0);
        out_ready=1; tick(); check_state(2,2001,0);
        out_data=2002; tick(); check_state(2,2001,1);
        out_data=2001; tick(); check_state(2,2001,1);
        restart(); out_valid=1; tick(); check_state(0,0,4);
        restart(); in_valid=1; repeat(4) tick(); check_state(3,0,8);
        restart(); in_valid=1; out_valid=1; in_data=5; out_data=4; out_keep=1;
        tick(); check_state(0,0,3);
        reset_n=0; tick(); check_state(0,0,0);
        $display("PASS paired streams, 2000 full-buffer replacements and first mismatch");
        $finish;
    end
endmodule
