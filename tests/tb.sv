module tb #(parameter integer B=4, W=32);
    bit clk,reset_n,clear,tvalid,tready,tlast;
    bit [8*B-1:0] tdata;
    bit [B-1:0] tkeep;
    wire [W-1:0] cycles,beats,packets,bytes_seen,stalls,longest_stall,first_fault_cycle;
    wire [2:0] first_fault;
    wire saturated;
    axis_monitor #(.BYTES(B),.WIDTH(W)) dut(.*);
    integer f,g;
    initial begin
        f=$fopen("stim.txt","r");
        g=$fopen("actual.txt","w");
        if (f == 0 || g == 0) $fatal;
        while ($fscanf(f,"%d %d %d %d %d %h %h",reset_n,clear,tvalid,tready,tlast,tkeep,tdata)==7) begin
            #5 clk=1;
            #1 $fdisplay(g,"%0d %0d %0d %0d %0d %0d %0d %0d %0d",
                cycles,beats,packets,bytes_seen,stalls,longest_stall,first_fault,first_fault_cycle,saturated);
            #4 clk=0;
        end
        $fclose(f); $fclose(g);
        $finish;
    end
endmodule
