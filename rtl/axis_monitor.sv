// Passive, single-clock AXI4-Stream tap. BYTES >= 1, WIDTH >= 1.
// Assumes TSTRB absent. See README for counter and event semantics.
module axis_monitor #(
    parameter integer BYTES = 4,
    parameter integer WIDTH = 32
)(
    input wire clk, reset_n, clear, tvalid, tready, tlast,
    input wire [BYTES*8-1:0] tdata,
    input wire [BYTES-1:0] tkeep,
    output logic [WIDTH-1:0] cycles, beats, packets, bytes_seen,
    output logic [WIDTH-1:0] stalls, longest_stall, first_fault_cycle,
    output logic [2:0] first_fault,
    output logic saturated
);
    logic [WIDTH-1:0] run_len;
    logic held, old_last;
    logic [BYTES*8-1:0] old_data;
    logic [BYTES-1:0] old_keep;
    wire stall = tvalid && !tready;
    wire accepted = tvalid && tready;
    // A source may not withdraw a pending transfer or change active bytes.
    wire [BYTES-1:0] changed;
    for (genvar i=0; i<BYTES; i=i+1) begin : lanes
        assign changed[i] = old_keep[i] &&
            (old_data[i*8+:8] != tdata[i*8+:8]);
    end
    wire [2:0] fault = !held ? 3'b000 : !tvalid ? 3'b001 :
        {|changed, (old_last != tlast || old_keep != tkeep), 1'b0};

    localparam integer SUM = WIDTH + $clog2(BYTES+1);
    wire [SUM-1:0] next_bytes = SUM'(bytes_seen) + SUM'($countones(tkeep));
    wire byte_overflow = |next_bytes[SUM-1:WIDTH];
    function automatic [WIDTH-1:0] inc(input [WIDTH-1:0] x);
        inc = (&x) ? x : x + 1'b1;
    endfunction
    always @(posedge clk) begin
        if (!reset_n || clear) begin
            cycles <= 0; beats <= 0; packets <= 0; bytes_seen <= 0;
            stalls <= 0; longest_stall <= 0; run_len <= 0;
            first_fault <= 0; first_fault_cycle <= 0; saturated <= 0;
            held <= 0; old_data <= 0; old_keep <= 0; old_last <= 0;
        end else begin
            cycles <= inc(cycles);
            if (&cycles || (accepted && byte_overflow)) saturated <= 1;
            if (accepted) begin
                beats <= inc(beats);
                bytes_seen <= byte_overflow ? {WIDTH{1'b1}} : next_bytes[WIDTH-1:0];
                if (tlast) packets <= inc(packets);
            end
            if (stall) begin
                stalls <= inc(stalls);
                run_len <= inc(run_len);
                if (run_len == longest_stall) longest_stall <= inc(run_len);
                old_data <= tdata; old_keep <= tkeep; old_last <= tlast;
            end else run_len <= 0;
            held <= stall;
            if (first_fault == 0 && fault != 0) begin
                first_fault <= fault;
                first_fault_cycle <= inc(cycles);
            end
        end
    end
endmodule
