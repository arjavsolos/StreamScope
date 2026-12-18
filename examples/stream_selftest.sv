// Board-neutral demonstration. All inputs must be synchronous to clk.
// Pulse start when idle. mode selects the intentional source error.
// 0 clean, 1 withdraw VALID, 2 change LAST, 3 change a payload byte.
module stream_selftest(
    input wire clk, reset_n, start,
    input wire [1:0] mode,
    input wire [31:0] seed,
    output wire busy,
    output logic done, passed,
    output wire [2:0] detected,
    output wire [7:0] fault_cycle
);
    logic [3:0] step;
    logic [1:0] test_mode;
    logic [31:0] word_in;
    wire [7:0] cycles, beats, packets, bytes_seen, stalls, longest;
    wire clipped;
    wire begin_test=start && !busy;
    assign busy=step!=0;
    // 1: first transfer. 2,3: blocked. 4: accept pending transfer unless
    // VALID withdrawn. 5: partial final beat. 6: evaluate saved counters.
    wire valid=step>=1 && step<=5 && !(step==4 && test_mode==1);
    wire ready=step!=2 && step!=3;
    wire last=step==5 || (step==4 && test_mode==2);
    wire [31:0] data=step==4 && test_mode==3 ? word_in^32'h1 : word_in;
    wire [2:0] expected_fault=test_mode==3 ? 3'd4 : {1'b0,test_mode};
    axis_monitor #(.WIDTH(8)) monitor(
        .clk(clk), .reset_n(reset_n), .clear(begin_test),
        .tvalid(valid), .tready(ready), .tlast(last),
        .tkeep(step==5 ? 4'b0011 : 4'b1111), .tdata(data),
        .cycles(cycles), .beats(beats), .packets(packets), .bytes_seen(bytes_seen),
        .stalls(stalls), .longest_stall(longest), .saturated(clipped),
        .first_fault(detected), .first_fault_cycle(fault_cycle)
    );
    always @(posedge clk) begin
        if (!reset_n) begin
            step<=0; done<=0; passed<=0; word_in<=0; test_mode<=0;
        end else if (begin_test) begin
            step<=1; done<=0; passed<=0; test_mode<=mode; word_in<=seed;
        end else if (step==6) begin
            step<=0; done<=1;
            passed<=cycles==5 && !clipped && longest==2 && stalls==2 &&
                    beats==(test_mode==1 ? 2 : 3) &&
                    packets==(test_mode==2 ? 2 : 1) &&
                    bytes_seen==(test_mode==1 ? 6 : 10) &&
                    detected==expected_fault && fault_cycle==(test_mode==0 ? 0 : 4);
        end else if (busy) begin
            step<=step+1'b1;
            if (valid && ready) word_in<=word_in+1'b1;
        end
    end
endmodule
