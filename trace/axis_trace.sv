// Passive 32-bit tap. arm discards previous history. Manual trigger samples
// the same edge as the request. Trigger and payload travel together.
module axis_trace #(
    parameter integer AW=8, POST=32
)(
    input wire clk, reset_n, arm, manual,
    input wire tvalid, tready, tlast,
    input wire [3:0] tkeep,
    input wire [31:0] tdata,
    input wire [AW-1:0] index_in,
    output wire [38:0] result,
    output wire frozen,
    output wire [AW:0] count,
    output logic [2:0] cause,
    output logic [31:0] event_cycle
);
    wire [2:0] fault;
    wire [31:0] cycles;
    wire [31:0] beats, packets, bytes_seen, stalls, longest_stall, first_fault_cycle;
    wire saturated;
    axis_monitor monitor(.clear(arm),.first_fault(fault),.*);
    logic [38:0] delayed;
    logic valid_q, manual_q, triggered, armed;
    wire fire=valid_q && !triggered && (manual_q || |fault);
    always @(posedge clk) begin
        delayed<={tvalid,tready,tlast,tkeep,tdata};
        manual_q<=manual;
        if (!reset_n || arm) begin
            valid_q<=0;
            armed<=reset_n && arm;
            triggered<=0;
            cause<=0;
            event_cycle<=0;
        end else begin
            valid_q<=armed;
            if (fire) begin
                triggered<=1;
                cause<=fault;
                event_cycle<=cycles;
            end
        end
    end
    trace_ring #(.AW(AW),.POST(POST)) ring_mem(
        .sample_en(valid_q),.trigger(fire),.sample(delayed),.*
    );
endmodule
