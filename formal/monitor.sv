// One symbolic step represents one clock edge. Arbitrary source, including violations.
module proof(input wire clk, reset_n, clear, tvalid, tready, tlast,
             input wire [15:0] tdata, input wire [1:0] tkeep);
    wire [2:0] cycles, beats, packets, bytes_seen, stalls, longest_stall;
    wire [2:0] first_fault, first_fault_cycle;
    wire saturated;
    axis_monitor #(.BYTES(2), .WIDTH(3)) dut(.*);
    reg started=0;
    reg [4:0] ticks=0, accepted=0, blocked=0, ends=0, total=0, run=0, peak=0;
    reg [2:0] expected=0, when_fault=0;
    reg waiting=0;
    reg [15:0] prev_data;
    reg [1:0] prev_keep;
    reg prev_last;
    wire [15:0] mask={{8{prev_keep[1]}},{8{prev_keep[0]}}};
    wire changed=|(mask & (tdata ^ prev_data));
    wire metadata=prev_keep!=tkeep || prev_last!=tlast;
    function automatic [2:0] clip(input [4:0] n);
        clip=n>7 ? 3'd7 : n[2:0];
    endfunction
    always @(posedge clk) begin
        if (!started) assume(!reset_n);
        started<=1;
        if (started) begin
            assert(cycles==clip(ticks));
            assert(beats==clip(accepted));
            assert(packets==clip(ends));
            assert(bytes_seen==clip(total));
            assert(stalls==clip(blocked));
            assert(longest_stall==clip(peak));
            assert(saturated==(ticks>7 || total>7));
            assert(first_fault==expected);
            assert(first_fault_cycle==when_fault);
        end
        if (!reset_n || clear) begin
            ticks<=0; accepted<=0; blocked<=0; ends<=0; total<=0; run<=0; peak<=0;
            expected<=0; when_fault<=0; waiting<=0;
        end else begin
            ticks<=ticks+1;
            if (tvalid && tready) begin
                accepted<=accepted+1;
                ends<=ends+tlast;
                total<=total+tkeep[0]+tkeep[1];
            end
            if (tvalid && !tready) begin
                blocked<=blocked+1;
                run<=run+1;
                if (run+1>peak) peak<=run+1;
            end else run<=0;
            waiting<=tvalid && !tready;
            prev_data<=tdata; prev_keep<=tkeep; prev_last<=tlast;
            if (!expected && waiting && (!tvalid || changed || metadata)) begin
                expected<=!tvalid ? 3'd1 : {changed,metadata,1'b0};
                when_fault<=clip(ticks+1);
            end
        end
    end
endmodule
