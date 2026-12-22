module bench;
    bit clk, reset_n, tvalid, tready, tlast;
    bit [3:0] tkeep;
    bit [31:0] tdata;
    wire [2:0] first_fault;
    always #5 clk = !clk;
    axis_monitor dut (
        .clk, .reset_n, .clear(1'b0), .tvalid, .tready, .tlast, .tkeep, .tdata,
        .first_fault, .cycles(), .beats(), .packets(), .bytes_seen(), .stalls(),
        .longest_stall(), .first_fault_cycle(), .saturated()
    );

    initial begin
        integer src, dst, count;
        src = $fopen("stimulus.txt", "r");
        dst = $fopen("faults.txt", "w");
        if (src == 0 || dst == 0) $fatal(1, "File open failed");
        count = 0;
        while ($fscanf(src, "%h %h %h %h %h %h", reset_n, tvalid, tready, tlast, tkeep, tdata) == 6) begin
            @(negedge clk);
            count++;
            if (count % 3 == 0) $fdisplay(dst, "%0d", first_fault);
        end
        $fclose(src);
        $fclose(dst);
        $finish;
    end
endmodule
