module tb_selftest;
    bit clk, reset_n, start;
    bit [1:0] mode;
    bit [31:0] seed;
    wire busy, done, passed;
    wire [2:0] detected;
    wire [7:0] fault_cycle;
    stream_selftest dut(.*);
    task automatic tick;
        #5 clk=1; #5 clk=0;
    endtask
    initial begin
        tick(); reset_n=1; start=1; tick(); start=0; tick();
        reset_n=0; tick();
        if (busy || done || passed || detected!=0) $fatal;
        reset_n=1;
        for (int i=0;i<256;i++) begin
            mode=i[1:0]; seed=i==3 ? 32'hffffffff : $urandom;
            start=1; tick(); start=0;
            mode=0; seed=0;
            repeat (5) begin
                if (!busy || done || passed) $fatal;
                tick();
            end
            tick();
            if (busy || !done || !passed || fault_cycle!=(i[1:0]==0 ? 0 : 4))
                $fatal(1,"self-test %d detected %d",i,detected);
            repeat (3) tick();
            if (!passed || !done) $fatal;
        end
        $display("PASS 256 self-tests across four modes");
        $finish;
    end
endmodule
