`timescale 1ns/1ps
module bench;
    bit clk;
    logic reset_n, tvalid, tready, tlast;
    logic [3:0] tkeep;
    logic [31:0] tdata;
    wire [2:0] first_fault;
    wire [31:0] cycles, beats, packets, bytes_seen, stalls, longest_stall, first_fault_cycle;
    wire saturated;
    always #5 clk = !clk;
    axis_monitor dut (
        .clk, .reset_n, .clear(1'b0), .tvalid, .tready, .tlast, .tkeep, .tdata,
        .first_fault, .cycles, .beats, .packets, .bytes_seen, .stalls,
        .longest_stall, .first_fault_cycle, .saturated
    );

    initial begin
        integer src, dst, fields;
        $dumpfile("bus.vcd");
        $dumpvars(0, bench);
        src = $fopen("stimulus.txt", "r");
        dst = $fopen("samples.txt", "w");
        if (src == 0 || dst == 0) $fatal(1, "File open failed");
        fields = $fscanf(src, "%h %h %h %h %h %h", reset_n, tvalid, tready, tlast, tkeep, tdata);
        while (fields == 6) begin
            @(negedge clk);
            $fdisplay(dst, "%0d %0d %0d %0d %0d %0d %0d %0d %0d",
                      cycles, beats, packets, bytes_seen, stalls, longest_stall,
                      first_fault, first_fault_cycle, saturated);
            fields = $fscanf(src, "%h %h %h %h %h %h", reset_n, tvalid, tready, tlast, tkeep, tdata);
        end
        if (fields != -1 && !$feof(src)) $fatal(1, "Invalid sample");
        $fclose(src);
        $fclose(dst);
        $finish;
    end
endmodule
